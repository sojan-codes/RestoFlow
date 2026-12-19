# Architecture

## 1. Overview

One Django application serves the API and WebSockets. One React application serves every user interface. PostgreSQL holds all permanent data, and Redis passes live events between server processes in production.

```mermaid
flowchart LR
  B[Browser: React app] -->|HTTPS| P[Reverse proxy]
  P -->|static files| F[Built frontend]
  P -->|/api REST| D[Django on ASGI]
  P -->|/ws WebSocket| D
  D --> PG[(PostgreSQL)]
  D <-->|live events| R[(Redis)]
  W[Job worker] --> PG
  W -->|verify payment| X[eSewa / Khalti]
  D -->|start payment| X
```

Everything here is built except the real payment providers (section 6). `deploy/` has the proxy and the containers.

This is a modular monolith. Orders, stock, bills and payments need to change together in one database transaction, which separate services would make much harder for no present benefit.

## 2. Backend structure

Each area is a Django app under `backend/apps/`. They are:

| App | Holds | Phase |
|---|---|---|
| `core` | Health checks, error format, CSRF, attempt limits, email sending | 0, 1 (exists) |
| `accounts` | User identity, registration, sign-in, password reset | 0, 1 (exists) |
| `audit` | Audit log | 1 (exists) |
| `platform_admin` | Platform staff, restaurant accounts, settings | 1 (exists) |
| `applications` | Public applications, review and approval | 1 (exists) |
| `exports` | Data export for owners | 1 (exists) |
| `tenancy` | Restaurants, branches, tenant context, isolation tools | 1 (exists) |
| `access` | Memberships, invitations, roles, permissions, ownership, base views | 1 (exists) |
| `menu`, `tables` | Menu; tables, QR codes, floors | 2 (exists) |
| `orders` | Visits, carts, orders, kitchen, pickup | 3 (exists) |
| `discovery` | The public marketplace: search across restaurants | 3 (exists) |
| `billing` | Bills, receipts, discounts, payments, and the payment providers | 4 (exists) |
| `inventory`, `workforce` | Stock, recipes, purchases; shifts, tasks, day reports, expenses, pay | 5 (exist) |
| `notifications` | Notices for staff | 5 (exists) |
| `engagement` | Reservations, reviews, complaints, loyalty points | 6 (exists) |
| `messaging` | Chatbot, conversations with guests, team chat | 6 (exists) |
| `support` | Support tickets, and access grants for platform staff | 6 (exists) |
| `website` | Colours and sections of the public page | 7 (exists) |
| `reports` | Finance and staff reports, and counts for the platform | 8 (exists) |

Rules inside an app:

- **Views** handle HTTP and check permission. They contain no business rules.
- **`services.py`** holds operations that change data. Each runs in a transaction.
- **`selectors.py`** holds non-trivial reads, when an app needs it.
- Plain records without rules of their own, such as floors, use `resource()` in `apps/access/resources.py` instead of views of their own.
- An app changes another app's data only through that app's services.

## 3. How a tenant request works

1. The URL names the restaurant: `/api/v1/restaurants/{restaurant_id}/...`.
2. `TenantAPIView` opens a transaction and tells PostgreSQL the current restaurant with `set_config('app.restaurant_id', ..., true)`. The setting ends with the transaction, so it cannot leak into the next request on that connection.
3. Before any endpoint code runs, it looks for the signed-in user's active membership. If there is none, it answers 404, so outsiders cannot learn which restaurants exist. If the restaurant is suspended, it answers 403.
4. `BranchAPIView` also checks that the member may work at the branch in the URL. Each endpoint names the permission it needs, and these views check it.
5. Queries on tenant tables are filtered by the current restaurant automatically, and raise an error if there is none. Row-level security repeats the same restriction underneath.
6. If the request fails, everything it wrote is rolled back.

A request never chooses its tenant through a header or body field.

Public pages find the restaurant by its slug (`/r/{slug}`) and then follow steps 2 and 5 with public data only.

Code outside a request, such as a job or command, uses the same `tenant_context(restaurant_id)` block. It refuses to switch to a second restaurant while one is open. A separate `user_context(user_id)` lets a person list their own memberships and nothing else; the two cannot be combined. There is deliberately no way to see all restaurants' data at once, and platform figures do without it (decision D40).

Calls to outside services, such as payment providers, must happen outside this transaction. Otherwise a slow provider would hold database locks.

## 4. Real-time design

- Staff screens join groups named by restaurant, branch and topic, for example the kitchen of one branch. The server chooses the groups after checking permission.
- Events are sent only after the database transaction commits, so a screen never hears about an order that was rolled back.
- An event says what changed (type, ID, version). The client then loads the data through the API, where permissions are checked again.
- Delivery is not guaranteed. On connecting or reconnecting, a client reloads current data.
- When someone's access changes, the server closes their open sockets.

## 5. Frontend structure

One React application, with areas split into separately loaded bundles so a customer's phone does not download the staff screens or 3D code:

- **Customers:** `/` and `/restaurants` to find a place, `/r/{slug}` a restaurant and its menu, `/r/{slug}/visit` ordering, `/my-orders`
- **Restaurant owners who want to join:** `/partner`, `/apply`
- **Restaurant staff:** `/manage/{restaurant}`
- **Platform staff:** `/platform`

Each area has its own navigation, and nobody needs to pass through another one. `/home` lists the places where a person works.

The design system is in `src/index.css` (colours, type, motion) and `src/components/ui.tsx`. Screens use those colours by name, so a part of the page can be themed, as the dark kitchen screen does.

Server data lives in TanStack Query. API types are generated from the backend's OpenAPI schema, so a changed endpoint shows up as a type error.

React-Konva draws floor plans from above, and Three.js in 3D. Both are loaded only when someone opens a plan. The editor, the live view and the 3D view read the same saved layout and share their measures in `src/lib/floor.ts`, so they cannot disagree.

## 6. Payments

Every provider implements the same small interface in `apps/billing/providers/`: start a payment, and check what became of it.

1. The server creates a payment record with the amount taken from the bill.
2. The customer pays on the provider's page.
3. Any return to our site, callback or screenshot is only a hint that it is time to check.
4. The server asks the provider directly and compares reference, amount and status with its own record.
5. In one transaction, with the payment row locked, it marks the payment verified and updates the bill. A repeated callback finds the work already done and changes nothing.
6. Background jobs re-check payments that stay pending, covering customers who close the page. `manage.py check_payments` runs every few minutes and makes up for jobs that were lost.

No transaction is open while the server waits for a provider. A payment with another amount or currency than expected is marked as failed and logged. Money that arrives late is still accepted, and shows up as too much if the bill was paid in the meantime.

What the providers' documentation says today:

- **eSewa** has a status check that takes `product_code`, `total_amount` and `transaction_uuid` ([eSewa ePay v2](https://developer.esewa.com.np/pages/Epay-V2)). Sources disagree on the test server's address, so confirm it before building.
- **Khalti** has a lookup request that takes the payment's `pidx`, and tells merchants to use it as the final check ([Khalti ePayment](https://docs.khalti.com/khalti-epayment)). Confirm the full list of statuses before building.

On 2026-12-18 the eSewa page above answered 404, so nothing about it could be confirmed. Khalti's page could be read: a sandbox at `https://dev.khalti.com/api/v2/` with `/epayment/initiate/` and `/epayment/lookup/`, amounts in paisa, and only `Completed` counts as paid. It needs a merchant account, and its answers include a merchant fee.

Because nothing may cost money without permission (decision D25), neither is built. The **simulated** provider stands in for them. It has its own records and its own page, so the code around it is what a real one would use.

## 7. Independent deployment

The same code runs in two modes, set by configuration:

- **Platform**: public registration, approval, many restaurants.
- **Single restaurant** (`SINGLE_RESTAURANT=true`): there are no applications and no marketplace, the start page is the restaurant's own, and `setup_restaurant` creates it. Guests can still make accounts.

The single mode still uses `restaurant_id` everywhere, so there is one code path to test and a restaurant could later be moved between installations. Files are stored through Django's storage interface: local disk by default, or any S3-compatible service.

## 8. Decisions

**D1. One shared database and schema.** Each tenant row carries `restaurant_id`. A schema or database per restaurant isolates more strongly, but every migration must then run once per restaurant, and platform reports must query them all. The risk of this choice is a forgotten filter, which D2 and D3 address.

**D2. Row-level security as a second barrier.** If application code forgets a filter, PostgreSQL still returns only the current restaurant's rows, or none if no restaurant is set. It does not protect against code that deliberately sets the wrong restaurant, or an attacker who can run any SQL. It requires a database role that is not a superuser and lacks `BYPASSRLS`; the app checks this on every new connection and refuses to run otherwise.

**D3. Composite foreign keys between tenant tables.** Our test showed row-level security does *not* stop restaurant A's row from pointing at restaurant B's row, because foreign key checks ignore it. Including `restaurant_id` in the key makes the database refuse. Django cannot declare these, so a migration operation, `AddTenantForeignKey`, adds them. This needs PostgreSQL 15 or newer.

**D4. Session cookies instead of JWTs.** The app and API share one origin. An HttpOnly cookie cannot be read by injected scripts, access can be revoked at once, and WebSockets use the same login. Every request that changes data needs a CSRF token, including sign-in itself. If a mobile app or public API is added later, it can get its own token system.

**D5. Separate platform and restaurant permissions.** Working for the platform gives no automatic access to a restaurant's operations. One combined role list would make it easy to grant too much.

**D6. WebSocket events carry IDs, not data.** This costs one more request per event, but leaves one place where permissions are checked.

**D7. One codebase for both deployment modes.** A separate single-restaurant edition would drift from the main one.

**D8. No Django admin site.** Its superuser skips tenant checks and our audit log. Platform staff will use the platform's own screens.

**D9. Versions.** Django 5.2 is a long-term release supported until [April 2028](https://docs.djangoproject.com/en/dev/releases/6.2/); moving to 6.2 LTS is planned work after its release, expected in April 2027. Python 3.14 provides time-ordered UUIDs (`uuid7`). TypeScript stays at 5.9 because the linter and the API type generator do not support version 7 yet.

**D10. Background jobs in PostgreSQL.** Emails, payment checks and reports need a job queue. A PostgreSQL-backed one saves running another service, and a job can be saved in the same transaction as the data it concerns. We use `django-tasks` with its database backend, because it has the same interface as the task system built into Django 6, which makes the later upgrade simple. It does not retry failed jobs, so `apps/core/mail.py` does that for email. A job that is interrupted, for example by a power cut, stays marked as running and is not repeated. That is acceptable for account emails, but must be solved before jobs handle payments (Phase 4).

**D11. Open registration, but an account is only an identity.** Anyone can create an account, because restaurant applicants, invited staff and later customers all need one. It carries no access: that comes only from a membership, which is created when a restaurant is approved or an owner adds someone. The password is chosen after the email address is confirmed, so nobody can prepare an account for someone else's address and wait for them to use it.

**D12. Our own attempt limits, in PostgreSQL.** They must be shared by all server processes and work without Redis. Counting failures per account alone would let anyone lock a restaurant's staff out on a busy evening. So a browser that has signed in before has its own count, which strangers cannot use up.

**D13. The audit log is protected in PostgreSQL, not only in code.** There is no policy for changing or deleting records, a trigger refuses any attempt, and in production the app's role does not hold those rights at all. Each kind of event has a fixed list of details it may carry, so a password or token cannot be logged by accident. A change and its record are saved together: if one fails, neither happens.

**D14. Platform events and restaurant events are kept apart in the same log.** Without this, an administrator allowed to read the audit log would also see what happens inside every restaurant. Row-level security decides which kind is visible.

**D15. Platform Owners are created only on the server.** No API can appoint, change or remove an Owner. So someone who steals an Owner's session cannot make themselves a permanent Owner or remove the real one, and the platform cannot lose its last Owner through the website.

**D16. Changes to access in one restaurant happen one at a time.** Each change locks the restaurant's row, then looks up the acting person's own access again before deciding. Without this, two changes at the same moment could add up to something neither would allow, or a manager could still use power that was just taken away. The lock does not hold up orders or other work.

**D17. Staff join by invitation.** An owner or manager enters an email address, and the person accepts from their own account. Nobody is added to a restaurant without knowing, and a manager cannot use the form to find out who has an account.

**D18. Owners are protected from everyone, including each other.** The ordinary staff endpoints never change an owner's access, so a restaurant cannot lose its owner by mistake. Ownership has its own process, described in D19.

**D19. Changing ownership needs several independent proofs.** The password shows it is the right person, a link to the owner's own mailbox stops someone with only a stolen session or password, and the new owner has to accept. Recovery by the platform cannot have the owner's proof, so it has a week's delay and notices to everyone who could object. See [OWNERSHIP.md](OWNERSHIP.md).

**D20. The password is confirmed at its own endpoint.** It then counts for five minutes in that session. Checking it inside the sensitive request would have a flaw: refused restaurant requests are rolled back, which would also erase the count of wrong passwords.

**D21. Applicants do not need an account.** The form is public, and a link sent by email proves the address before anyone reviews it. Approval creates the restaurant without an owner and invites the applicant, so approving never gives anyone access by itself.

**D22. Exports are made by a job and stored encrypted.** Each file has its own key, kept only in the database. The file alone is useless, also in an old backup, and deleting the key destroys every copy. Each row is checked once more while it is written, and every tenant table must be either exported or listed with a reason.

**D23. QR tokens are stored as they are.** A password must never be readable in the database, but a QR code is printed on a table where anyone can read it, and it allows only ordering there. Keeping the token lets staff print the same code again. Replacing a code makes the old one useless.

**D24. Uploaded pictures are drawn anew.** Only JPEG, PNG and WebP are read, and each is saved as a new WebP file. This removes the location that phones store in photos, and anything hidden in the file.

**D25. Nothing that costs money.** The project owner decided on 2026-12-18 that the project uses no paid service, API or licence without their permission. Where a feature would need one, we build a free local alternative.

**D26. The marketplace searches a separate copy.** Guests search across restaurants, which row-level security rightly prevents on tenant tables. So `discovery` keeps its own table with only what a restaurant's public page shows anyway. One function writes it, naming each field, and only for restaurants that chose to be listed. Whether a restaurant may be shown is looked up again at every search, so a suspension counts at once.

**D27. An order's status follows from its items.** Kitchens finish dishes one by one. Keeping a separate status for the order would let the two disagree. Guests can change a dish while it is `waiting`; from `preparing` on, cancelling takes a permission and a reason.

**D28. A repeated request does its work once.** Placing an order needs a random key from the browser. The answer is stored in the same transaction as the order, so there is never one without the other, and a second request with the same key waits for the first and gets its answer.

**D29. Pickup needs an account, ordering at a table does not.** At a table, the staff can see who ordered. Someone ordering from elsewhere must be reachable, and a confirmed email address stops most pranks. Home delivery is not planned.

**D30. Splitting by dish makes several bills; splitting by amount makes several payments.** A bill lists dishes, so people who pay for their own dishes each get a bill. People who share everything pay parts of one bill. A dish can be on one valid bill only, and cannot change while it is.

**D31. Simulated payments are a provider like any other, but never count as money.** They run through the same steps as real ones would, so the path is tested. Each is marked in the database, every screen and receipt says so, and sums of income must leave them out. The server has to allow them (`ALLOW_SIMULATED_PAYMENTS`, off by default), and the restaurant has to switch them on.

**D32. Stock goes down when cooking starts, and may go below zero.** That is the moment the ingredients are used, whatever happens to the dish afterwards. The number in the books is often a little wrong, so it never stops the kitchen. A number below zero shows up as "please count it again".

**D33. The chatbot follows rules and uses no language model.** It looks for words, first in the restaurant's own rules, then in its menu, and answers from the restaurant's data. It costs nothing, never invents an answer, and passes on to a person what it does not understand.

**D34. Hidden reviews still count.** A restaurant can hide an abusive text, but not improve its rating that way.

**D35. Loyalty points are a ledger.** The balance is the sum of entries that cannot be changed. Points used on a bill are a reduction like any other, so tax and service charge follow from the same rules. A refund takes earned points back in proportion to the money, but never more than the guest still has, so nobody owes points. Once all the money of a bill is given back, the points spent on it return too.

**D36. Support access is a kind of access, not a membership.** A grant gives `TenantAPIView` an object that looks like a member's access, with a fixed set of permissions for looking, and only for requests that read. So every endpoint checks it in the same way, and a new endpoint is closed to it unless its permission is in the list.

**D37. A layout is one JSON document with a version.** Tables in it are named by ID and checked against the floor, and everything else is decoration. A plan is always saved as a whole, so two people who edit at once would overwrite each other: the version turns that into an error instead.

**D38. The website is made of typed sections, never of HTML.** Owners choose from a list of kinds and fill in text, pictures and dishes. So no script can get onto the page, it works on every phone, and a later design applies to everyone. Colours are refused when text on them would be hard to read.

**D39. Money counts when it moves.** Income is verified payments less refunds, on the business day they happened, not bills that were written. So a report agrees with the till and the bank. The tax inside it is taken out before profit, as the same share that it has on each bill. Pay is taken off only for the whole restaurant, and only for people who may see salaries.

**D40. Platform figures are added up by a job.** Reading across restaurants would need a hole in row-level security. Instead the daily cleanup opens one restaurant after the other and stores five sums for the whole platform. People of the platform see how it grows, and nothing about any one restaurant.

**D41. Two-factor codes are checked together with the password.** The browser sends the password again with the code, instead of a half-finished session being kept on the server. So there is no state in between that could be stolen or confused, and the same limits count both.

**D42. Plans are limits, not prices.** The platform decides what a plan includes, and nothing is charged (D25). Moving to a smaller plan deletes nothing: what exists can still be seen, but not changed.

**D43. The Content Security Policy lives in the Caddyfile only.** The preview of the built site reads it from there, so it is tried out in a browser and cannot differ from the real one. Styles may be inline, because the drawing libraries set them. Scripts may not.

**D44. Production is rehearsed, not only described.** `scripts/rehearse.py` runs the real role definitions, migrations, archiving, backup and restore in a cluster made for a minute. Tests cannot do this, because they run as one role.

**D45. What guests write is one inbox.** Most pages for staff show one branch, but a guest picks a branch on the public page without knowing who looks where. So the inbox holds the conversations of every branch where someone may answer, with the name of the branch, and each is answered at its own branch. Reviews and complaints work the same way. Notices about a branch carry its ID, and that of the entry, and following one switches to the branch and opens it.
