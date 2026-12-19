# Progress

Last updated: 2026-12-19

**Current phase:** All nine phases are built. What is left needs something from outside: see "Not done, and why".

On 2026-12-18 the project owner asked for all remaining phases to be built without waiting for approval in between.

## Start here

**State.** Everything on the roadmap that can be built on this machine is built, and committed on `main`. Nothing is published: there is no Git remote. At the last commit all checks passed: 870 backend tests, 44 frontend tests, 26 browser tests, 36 with `--production`, lint, types, build, and the 22 steps of `scripts/rehearse.py`.

**To start working again**, from the project folder:

1. `powershell -ExecutionPolicy Bypass -File scripts/dev-db.ps1 start`
2. `backend/.venv/Scripts/python .blocks/checks.py` runs every check in about five minutes. The browser tests come last and need most of it.
3. To use the site, start the three programs under "Running it" in `README.md`. The demo sign-ins are in `.local/demo-logins.txt`.

**Next steps, in this order.** The first three need the project owner.

1. Answer the open questions at the end of this file: tax and invoice rules, audit retention, rejected applications.
2. Provide a Linux test server with Docker, a domain name and an SMTP account.
3. Decide about a real payment provider, which needs a merchant account and may cost fees.
4. Then install on the test server by following `docs/INSTALL.md`, and correct `deploy/` where it does not work. Send a real email, and make and restore a backup there.
5. Arrange the external security review, and go through `docs/SECURITY.md`, section 6.

**Known issues**

- The containers have never been started. What runs inside them has: see "After Phase 9" below.
- The demo restaurant on this machine has 24 completed, unpaid visits of 2026-12-19 from an earlier version of `scripts/load_test.py`, so its reports count a few orders too many. New runs leave only cancelled orders, which no report counts.
- On Windows, stopping `npm run dev` or `npm run preview` from outside can leave its `node` process on port 5173 or 4173. In development, `db_worker` starts a second process that can stay behind in the same way.
- The limits of each security measure are in `docs/SECURITY.md`.

## Done

### Phase 0: planning and foundation

- Inspected the machine and recorded versions (below).
- Wrote the planning documents in `docs/`.
- Backend foundation: Django on ASGI, split settings, deny-by-default API, email-based user model with Argon2 password hashing, health endpoint, health WebSocket, OpenAPI schema.
- Frontend foundation: React, TypeScript, Vite, Tailwind, routing, typed API client generated from the backend schema, status page.
- Project-only PostgreSQL cluster, managed by `scripts/dev-db.ps1`.
- Tested the tenant-isolation design in a throwaway database.

### Phase 1, step 1: tenant isolation core

- Local Git repository, with the foundation as its first commit. Nothing is published.
- Restaurant, Branch, Membership and BranchAssignment tables, protected from the migration that creates them.
- `tenant_context()`, which ties a transaction to one restaurant and cannot outlive it.
- Base views that check membership, suspension and branch before any endpoint code runs.
- Three read-only endpoints: restaurant, branch list, branch.
- Refusal to run with a database role that skips row-level security.
- 83 backend tests. Removing any of 18 protections makes at least one fail.
- Migrations checked with data: upgrade, undo, redo, and a failure halfway.

### Phase 1, step 2: sign-in

- Registration by confirmed email, login, logout, current user and password reset. Backend only.
- CSRF checks on every request that changes data, including before sign-in.
- Sessions with a fixed 12-hour end, and stricter cookie settings in production.
- Attempt limits that a stranger cannot use to lock someone out.
- Background job queue and worker, used for account emails, with retries. A daily cleanup command.
- One error format for the whole API, and 401 for signed-out visitors.
- A read-only database policy that lets people list their own restaurants.
- `docs/DEPLOYMENT.md`, with production database roles that were tested as written.
- 159 backend tests. We also removed or weakened 38 protections one at a time. The tests caught 37; the test for the last one was fixed and now catches it too.

### Phase 1, step 3: platform staff and audit log

- Platform Owner, Administrator and Support roles. Only the Owner assigns them, and each permission is named explicitly.
- `manage.py create_platform_owner`, tested in a real console. Owners cannot be changed through the API.
- Audit log that PostgreSQL itself protects from changes, with platform and restaurant events kept apart.
- Records of sign-ins, refused access, staff changes and suspensions, saved together with the change.
- Endpoints for staff, restaurant accounts, suspension and the audit log.
- 246 backend tests. We also removed or weakened 45 protections one at a time. The tests caught 44; a test was added for the last one and now catches it too.

### Phase 1, step 4: restaurant roles and permissions

- Custom roles made of 43 named permissions, with six starting roles in every new restaurant.
- Permissions per branch, with exceptions for one person. A denial always wins.
- Six rules that stop managers from gaining or giving more than an owner allows, checked under a lock.
- Staff join by accepting an invitation from their own account.
- Every tenant endpoint must name the permission it needs, or it refuses everyone.
- Audit log page for each restaurant.
- Audit retention setting with a two-year minimum, less personal data in records, and a design for archiving.
- Upgrade tested with existing restaurants: staff keep their branches but get no permissions until an owner decides.
- 329 backend tests. We also removed or weakened 51 protections one at a time. The tests caught 48; they were then improved and now catch the other three too.

### Phase 1, step 5: applications, ownership and data export

- Public application form and status page, the first real screens. The email is confirmed before anyone reviews.
- Review by authorized platform staff. Approval creates the restaurant and invites the applicant as owner.
- Several owners, with adding, transfer and removal. Each needs a password, a link from the owner's mailbox, and acceptance.
- Recovery for owners who lost their account, started only by a Platform Owner, with a 7-day wait.
- Password confirmation before sensitive actions.
- Data export for owners, also while suspended: encrypted, checked three times, deleted after 24 hours.
- Emails to owners about suspension and every ownership change.
- 427 backend and 7 frontend tests. We also removed or weakened 61 protections one at a time. The tests caught 60; one was made stricter and now catches the last one too.
- The tests now refuse to run with development settings. Before, loading `.env` first could have made them delete real export files.

### Phase 1, step 6: screens

- Start page, sign-in, registration, password reset, and the pages that links in emails open.
- For restaurants: overview, staff, roles, owners, audit log and data export. For the platform: applications, restaurants with suspension and recovery, staff, audit log and settings.
- The menu shows only what the person may use. The API still decides.
- Sensitive actions ask for the password in a window and then continue.
- `manage.py seed_demo` fills a development database with a sample restaurant and sign-ins.
- Fixed: cancelling a recovery could leave a restaurant without any way to invite its first owner.
- 428 backend and 20 frontend tests. The path from application to a working manager and waiter was also walked through in Chrome with real emails.

### Phase 2: restaurant setup and public menu

- Branches with opening hours, and restaurant settings.
- Menu with categories, dishes, pictures and choices. Each branch can have its own prices and sell out of a dish.
- Floors and tables with printable QR codes that can be replaced.
- Public pages: list of restaurants, restaurant, menu, and the table behind a QR code.
- Migrations protect new tenant tables by themselves, and links between records of a branch cannot leave it.
- A test tries every endpoint as the wrong person. It finds new endpoints by itself.
- 518 backend and 28 frontend tests, and a walkthrough in Chrome on a computer and a phone screen.

### Phase 3: ordering, kitchen and marketplace

- Guests at a table share one cart on their own phones, and can change a dish until the kitchen starts on it.
- Orders for pickup, from anywhere, for people with an account.
- Kitchen screen, live service view for waiters, taking orders at the table, urgent orders, waiter calls, assigning waiters, and moving a party to another table.
- Live updates over WebSockets. In Chrome an order was in the kitchen after 0.85 seconds; the target is 2.
- The public site became a marketplace: search by place, dish, cuisine, distance and opening hours, with restaurants ranked by real orders. Registering a restaurant moved to its own area for partners.
- A new design system with its own type, colours and components, used on every screen.
- An overview for each branch with today's orders, value, tables and best sellers.
- Demo data with eight fictional restaurants, public-domain pictures and five weeks of orders.
- 590 backend and 33 frontend tests.

### Phase 4: billing and payments

- Bills for a whole table, for what one guest ordered, or for chosen dishes. A bill can be paid in equal parts or in any amounts.
- Tax, service charge and receipts are set by each restaurant. Everything starts at zero, because the rules are for the owner and an accountant to decide.
- Cash with change, card payments on the restaurant's own terminal, discounts, coupons, refunds and cancelled bills.
- Digital receipts with a link, which can also be printed.
- Online payment through a provider interface. The only provider is a **simulated** one with its own QR page. It is labelled on every screen and receipt, must be allowed on the server and switched on by the restaurant, and is stored apart from real money.
- eSewa and Khalti are not built: the documentation of eSewa could not be read (404), and Khalti needs a merchant account and mentions a merchant fee. See `docs/ARCHITECTURE.md`, section 6.
- Guests cannot leave with something unpaid, unless someone with the permission gives a reason, which goes into the audit log.
- 640 backend and 33 frontend tests, and the payment path in Chrome.
- One full test run stopped making progress while other programs were busy. It did not happen again, and the cause is not known. Tests now report where they hang after two minutes.

### Phase 5: stock, staff and expenses

- Ingredients, recipes for dishes and for choices, and stock per branch. When the kitchen starts on a dish, its ingredients come off the shelf.
- Counts, losses, purchases and suppliers. Every change of stock keeps its reason and cannot be rewritten.
- Notices in the navigation, for low stock and new tasks. Only people with the right permission get them.
- Shift plan, clocking in and out, tasks, expenses, and pay with its history.
- Closing the day: cash in the till against the books. Simulated payments are in none of the sums.
- 666 backend and 33 frontend tests, and all of it walked through in Chrome.

### Phase 6: customers and communication

- Reservations: guests ask for a table online, staff confirm one that is free, and write down calls. Two people cannot promise the same table at once.
- Reviews by people who really ate there, with replies. Hidden ones still count in the rating, which the marketplace shows.
- Complaints through to a resolution the guest can read, and loyalty points to earn and spend on a bill.
- A chatbot that follows rules and answers from the restaurant's own data. It passes on to a person, staff can take over, and conversations end with a closing message and keep their history.
- A team chat of its own, support tickets, and access for platform support: for one person, some areas, at most 72 hours, only looking, approved by the owner and logged.
- The menu no longer shows pages to managers of one branch that only work for the whole restaurant.
- 741 backend and 33 frontend tests, and all of it clicked through in Chrome. A guest's message reached the staff after 0.3 seconds.
- Two new blocks: `checks` runs every check side by side, `screens` photographs pages and reports errors. The backend tests now run in several processes, in about half the time.

### Phase 7: floor plans and website builder

- Plans for every floor, drawn by dragging tables, walls, doors, plants and more. With undo, exact measures, the keyboard, and several plans per floor.
- The service screen shows the plan live, from above or in 3D: who sits where, what is ready, what needs cleaning. Pressing a table opens it.
- The public page in the restaurant's own colours, with sections to choose from: favourite dishes, a story with a picture, gallery, questions, opening hours and more. The editor shows the real page while one types.
- Two people who edit at the same time cannot overwrite each other.
- 774 backend and 36 frontend tests, and all of it clicked through in Chrome.

### Phase 8: reports

- Income, spending and profit for any days up to a year, by day, for one branch or all side by side, against the days before. With the best-selling dishes, the busy hours, expenses by kind, and a file for a spreadsheet.
- Money counts when it moved, tax is taken out, simulated payments are in no sum, and pay is shown only to people who may see salaries. Tests compare every total with the bills, payments and refunds behind it.
- What each member of staff did: shifts, hours, lateness, parties, orders, payments and tasks.
- Analytics for the platform: counts only, added up by the daily job, so nobody there sees into a restaurant.
- 793 backend and 40 frontend tests.

### Phase 9: launch readiness

- Two-factor sign-in with any authenticator app and recovery codes. Platform staff and restaurant owners must use it in production. People can change their password while signed in.
- A strict Content Security Policy. Every staff screen was opened under it in Chrome, from the production build, without an error.
- Old audit records move into encrypted files that only an offline key opens. A separate database role does it, and PostgreSQL itself refuses to delete anything younger than 24 months.
- Backup, check and restore with `scripts/backup.py`. `scripts/rehearse.py` tries the real database roles, attacks on the audit log, archiving, backup and restore in a throwaway cluster: 22 steps, all passed.
- Files for containers, an installation guide, a scheduler, a system check that writes an email when something stops, and logs as JSON.
- Plans that limit branches, people and features, without prices. An installation can also belong to a single restaurant.
- **Redis was tried for the first time, and live updates broke after five quiet seconds.** The Redis library gives up on an answer after exactly as long as a message is waited for. Fixed, with a test. Afterwards an order at one server process was in the kitchen at another after 0.83 seconds.
- Load test: 8 tables ordering while 10 staff screens and 10 visitors were busy. 480 requests without an error, 95 % of them under 0.65 seconds, on one development process.
- Review of every screen on a computer and a phone. Phone tables now name their values, the audit log uses plain words, and each page has its own title. `axe-core` finds no breach of WCAG 2.2 AA on any of 50 pages.
- 833 backend and 40 frontend tests.

### After Phase 9: browser tests, and production without containers

- `backend/browser_tests` walks through whole journeys in Chrome: from the QR code to the receipt, a shared order paid in the demo, a reservation, a restaurant that applies and hires a waiter, two-factor sign-in and a forgotten password. It opens every menu entry as every kind of staff. Each run makes a site of its own and deletes it, so the demo data is not touched.
- With `--production` the same tests use the production settings, the real database roles, Redis, the scheduler, and Caddy with `deploy/Caddyfile` over HTTPS, with emails sent by SMTP to a small server inside the tests. Ten more tests look at headers, cookies, pictures, private files, upload size and logs.
- These found faults that are now fixed:
  - A cashier with the default role saw an error and no tables on the Service page, and so could not make a bill.
  - Floor plans kept their old width when a window got narrower, as when a tablet is turned.
  - In production, requests with a wrong host name filled the log with tracebacks, and the logs of the app and of the proxy held the addresses of table codes and receipts.
- A refund takes the loyalty points of that bill back in proportion, and returns points spent on it once all of its money is given back. Nobody falls below zero.
- Reading the container files again: `.dockerignore` now keeps `.env` and local programs out of the images, the database counts as ready only once its roles exist, and the role script works however the PostgreSQL image calls it. This was checked by reading and in parts, not by starting containers.
- The load test cancels its orders at the end.
- 839 backend, 40 frontend and 31 browser tests.

### Guest messages fixed on 2026-12-19

- Conversations were saved, but the inbox showed only the branch chosen in the menu, while guests choose a branch of their own. With two branches an owner got a notice and then found "No messages yet". The inbox now covers every branch, and notices of all kinds switch to the branch they are about.
- Guests have a live connection for their chat. Before, nobody who took over from the chatbot was seen until the guest wrote again.

### Website reviews, and an audit of reviews and complaints, on 2026-12-19

**The Reviews section that "did not appear".** Saving, publishing, the API and the public page all worked: the new section was in the database and on the page. It was not noticed, for these reasons, which are fixed:

- The page had a Reviews section already. The editor added a second one with the same content and headline, at the very bottom. It now marks what is there, and shows where, instead of repeating it.
- The preview stayed at the top, whatever was added. It now moves to the part being edited.
- A Reviews section drew nothing without reviews, while loading, or after an error. So at a new restaurant it really never appeared. It now always shows its headline, and says which of these it is.
- A public page that was open in another tab could stay old for up to a minute after publishing.

The demo restaurant on this machine still has both sections, because it is the owner's page. One can be removed in the editor.

**Reviews.** Already right: one for each visit and person, only after something was served, one to five stars, hidden ones still count, nothing across restaurants. Fixed or added: the list for staff covers every branch and updates by itself; a notice opens the review; authors see their review, the reply and whether it is hidden, and can change it; nobody reviews the restaurant they work at; the public page names the branch when there are several.

**Complaints.** Already right: saved with guest, restaurant and visit, permissions, and that resolving needs an answer. Fixed or added: the list covers every branch, so an open complaint no longer hides behind the chosen one, or behind resolved ones on a later page; a notice opens the complaint; staff see table, time and order numbers; guests can complain when the food never came; they see "sent", "being looked into" and "resolved" apart, and get the answer by email.

**Tests.** 870 backend, 44 frontend and 26 browser tests. `backend/browser_tests/test_voices.py` follows a review and a complaint from the guest's phone to the owner and back, and the section through the editor to the public page. It also passes with `--production`.

**Still open:** the reservations page shows only the chosen branch. A notice leads to the right one, but someone who opens the page at another branch does not see that a request is waiting.

## Not done, and why

1. **The containers in `deploy/` have never been started.** There is no Docker on the development machine. What runs inside them is tested together, but `compose.yaml` and the image builds are not, so the first start may need small corrections.
2. **No real payment provider.** eSewa and Khalti need a merchant account, and the project owner's permission for possible fees. Payments are simulated and labelled as such.
3. **No security review by someone from outside.** It cannot come from the people who built it.
4. **Real email has not been sent.** Development prints it unless `EMAIL_URL` is set in `backend/.env`, and the tests receive it themselves.
5. **Automatic accessibility checks find only part of the problems.** Nobody has used the site with a screen reader yet.
6. The interface is in English only. Its texts are in the code, so Nepali needs work in every screen.

Known limits are listed in `docs/SECURITY.md`.

## Next

See "Start here" at the top for the exact steps. Nothing is left to build from the roadmap that does not need a decision, an account or a server. `docs/INSTALL.md` describes the first installation, and the questions at the end of this file need answers before real guests come.

## Decisions

Reasons are in `docs/ARCHITECTURE.md`.

- D1: One shared database; every tenant row carries `restaurant_id`.
- D2: PostgreSQL row-level security backs up the application's own filtering.
- D3: Composite foreign keys stop links between two restaurants' rows.
- D4: Browser sessions in secure cookies, not tokens in browser storage.
- D5: Platform access and restaurant access are separate permission systems.
- D6: WebSocket events carry IDs only; clients fetch data through the API.
- D7: One codebase for the shared platform and for independent deployment.
- D8: No Django admin site.
- D9: Django 5.2 LTS, Python 3.14, TypeScript 5.9.
- D10: Background jobs run from a PostgreSQL-backed queue (`django-tasks`).
- D11: Anyone can create an account, but an account alone gives no access.
- D12: Attempt limits are kept in PostgreSQL, with a separate count for known browsers.
- D13: The audit log is protected in PostgreSQL, not only in code.
- D14: Platform events and restaurant events are kept apart in the same log.
- D15: Platform Owners are created only on the server.
- D16: Changes to access in one restaurant happen one at a time.
- D17: Staff join by invitation.
- D18: The ordinary staff endpoints never change an owner's access.
- D19: Changing ownership needs several independent proofs.
- D20: The password is confirmed at its own endpoint.
- D21: Applicants do not need an account.
- D22: Exports are made by a job and stored encrypted.
- D23: QR tokens are stored as they are, so codes can be printed again.
- D24: Uploaded pictures are drawn anew.
- D25: Nothing that costs money.
- D26: The marketplace searches a separate copy that holds only public details.
- D27: An order's status follows from its items.
- D28: A repeated request does its work once.
- D29: Pickup needs an account, ordering at a table does not.
- D30: Splitting by dish makes several bills; splitting by amount makes several payments.
- D31: Simulated payments are a provider like any other, but never count as money.
- D32: Stock goes down when cooking starts, and may go below zero.
- D33: The chatbot follows rules and uses no language model.
- D34: Hidden reviews still count.
- D35: Loyalty points are a ledger.
- D36: Support access is a kind of access, not a membership.
- D37: A floor layout is one JSON document with a version.
- D38: The website is made of typed sections, never of HTML.
- D39: Money counts when it moves.
- D40: Platform figures are added up by a job.
- D41: Two-factor codes are checked together with the password.
- D42: Plans are limits, not prices.
- D43: The Content Security Policy lives in the Caddyfile only.
- D44: Production is rehearsed, not only described.
- D45: What guests write is one inbox for all branches: messages, reviews and complaints.

Made by the project owner on 2026-12-18:

- MIT licence.
- The public website is for finding restaurants and ordering food. Owners have their own area.
- The frontend must look and feel like a professional product on every screen, with a review of the whole at the end.
- No paid service, API, subscription or licence without explicit permission. Payments are simulated and labelled as such, unless a provider is free to integrate.
- Launch market Nepal, with NPR and Asia/Kathmandu as defaults.
- Tax and invoice rules are settled before billing is built (Phase 4). The billing design stays flexible until then.
- Suspension blocks normal access for everyone at the restaurant. Records are kept, and authorized owners can export them. Both are built (step 5).

- Audit records are kept for at least two years. The Platform Owner can set a longer period. Older records will be archived securely, and personal data in records is kept to a minimum.

Made while building step 1:

- Membership and branch assignment moved forward from step 4, because employee and branch access could not be tested without them. Step 4 adds roles to the same table.
- The tenant context opens before the membership check, so that check is itself covered by row-level security.

## Environment notes

- Windows 11, Python 3.14.6, Node 24.18.0, PostgreSQL 18.4. Docker is not installed.
- The installed PostgreSQL service on port 5432 is not used or changed. The project runs its own cluster. Its port is in `backend/.env`: 5434 on this machine, because a PostgreSQL 19 service took 5433.
- Port 8000 was already taken by another program, so the backend uses 8010.
- Redis is only present inside WSL. Development does not need it; production does. It was tried with two server processes on 2026-12-19, and the browser tests with `--production` start one of their own there.
- Caddy 2.11.9 is in `.local/tools/caddy`, only for those tests.

## Open questions

1. Which tax and invoice rules must bills follow (VAT, service charge, numbering)? Needed before real guests pay, ideally from an accountant.
2. What does the law in Nepal require for keeping audit records? Needed before launch. Other open points are in `docs/AUDIT_RETENTION.md`, section 4.
3. How long should rejected applications be kept? They contain contact details.
