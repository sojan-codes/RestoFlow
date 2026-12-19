# API structure

Only the endpoints marked **(exists)** are built. The rest is the plan. Once an endpoint is built, `backend/openapi.yaml` is its exact definition.

## 1. Conventions

- Base path `/api/v1/`. A breaking change means a new version.
- JSON in and out, `snake_case` names, paths ending in `/`.
- Money is a decimal string (`"450.00"`) with its currency nearby. Times are ISO 8601 in UTC.
- Browser sessions use a secure cookie that scripts cannot read. Sessions end 12 hours after sign-in.
- Every request that changes data must send the `X-CSRFToken` header, even before sign-in. Get the token from `GET /auth/csrf/`, and again after signing in or out.
- Lists are paginated by cursor: `?cursor=...&limit=...`, returning `results` and `next_cursor`. Short lists, such as a restaurant's branches, return `results` only.
- Changes that matter beyond one field are named actions, such as `POST .../orders/{id}/accept/`, instead of setting a status directly.

### Status codes

| Code | Meaning |
|---|---|
| 400 | The input is invalid |
| 401 / 403 | Not signed in / not allowed |
| 404 | Does not exist, or belongs to a restaurant you have no access to |
| 409 | Conflicts with the current state, such as editing an item already being prepared |
| 429 | Too many requests |

A 429 response has a `Retry-After` header with the number of seconds to wait.

Someone at a suspended restaurant gets 403 with a message saying so. Outsiders still get 404.

A sensitive action without a recent password gives 403 with the code `password_confirmation_required`. Ask for the password, send it to `/auth/confirm-password/`, and try again.

A failed CSRF check gives 403 with the code `csrf_failed`. The frontend should get a new token and try once more.

Where a `branch_id` is asked for, `null` means every branch. Leaving it out is an error, so that this is always a deliberate choice.

Trying to go beyond your authority over other staff gives 403 with the code `beyond_authority`, `own_access` for yourself, or `owner_protected` for an owner.

### Errors

```json
{
  "error": {
    "code": "item_unavailable",
    "message": "Chicken momo is not available right now.",
    "fields": { "items.0.item_id": ["Not available at this branch."] }
  }
}
```

`code` is stable for programs; `message` is for people; `fields` appears only for invalid input.

### Safe retries

Placing an order, starting a payment, recording a payment and refunding require an `Idempotency-Key` header. Repeating a request with the same key returns the first result. Using the same key with different content returns 409.

### Editing the same thing at once

Changing a dish of an order sends the order's `version`. Orders and floor layouts carry a `version`. An update sends the version it was based on, and gets 409 if someone else changed it first.

## 2. Endpoints

`{r}` is `/restaurants/{restaurant_id}` and `{b}` is `{r}/branches/{branch_id}`.

### System

| Method and path | Access |
|---|---|
| `GET /health/` **(exists)** | Public |

### Accounts (Phase 1)

| Method and path | Purpose |
|---|---|
| `GET /auth/csrf/` **(exists)** | Get a CSRF token |
| `POST /auth/confirm-password/` **(exists)** | Confirm the password before a sensitive action. Counts for 5 minutes. |
| `POST /auth/register/` **(exists)** | Email a link for creating an account |
| `POST /auth/register/confirm/` **(exists)** | Create the account with the token, a name and a password |
| `POST /auth/login/` **(exists)** | Sign in. Returns the same as `/auth/me/`. |
| `POST /auth/logout/` **(exists)** | Sign out |
| `GET /auth/me/` **(exists)** | Current user, their platform role and permissions, and their restaurants. Permissions inside a restaurant come from `GET {r}/access/`. |
| `POST /auth/password-reset/` **(exists)** | Email a link for choosing a new password |
| `POST /auth/password-reset/confirm/` **(exists)** | Set the new password with the token. Signs out every device. |
| `POST /auth/ownership/confirm/`, `POST /auth/ownership/accept/` **(exist)** | The two links of an ownership change. Need a recent password. |
| `POST /auth/invitations/accept/` **(exists)** | Join a restaurant with the token from an invitation. Needs the account with the invited email. |

Registration and reset requests always answer 202, whether or not the email has an account. Failed sign-ins always give the same 401 with the code `invalid_credentials`.

Links in emails open the frontend pages `/application`, `/register/confirm`, `/reset-password`, `/join`, `/ownership/confirm` and `/ownership/accept`, with the token after `#token=`.

### Security of one's own account (Phase 9)

Each needs a recent password.

| Method and path | Purpose |
|---|---|
| `POST /auth/password/` **(exists)** | A new password. Signs out every other device. |
| `POST /auth/two-factor/begin/`, `.../confirm/` **(exist)** | A secret for the app, then a first code. Answers with ten recovery codes, once. |
| `POST /auth/two-factor/off/`, `.../recovery-codes/` **(exist)** | Switch it off with a code; make new recovery codes |

`POST /auth/login/` answers 401 with the code `code_required` when the password is right and a second factor is on. Send the same again with `code`. Owners and platform staff without one get 403 with `two_factor_required` until they set it up. What a plan leaves out answers 403 with `plan_limit`.

### Platform (Phase 1)

| Method and path | Purpose |
|---|---|
| `POST /applications/` **(exists)** | Public application form. Always answers 202. |
| `POST /applications/status/` **(exists)** | Public. Confirm the application with the emailed token, and see its status. |
| `GET /platform/applications/`, `.../{id}/` **(exist)** | Confirmed applications. Filter by `status`. Needs `platform.application.review`. |
| `POST .../{id}/approve/`, `.../reject/`, `.../resend-invitation/` **(exist)** | Approving can set the `slug`. Rejecting needs a `reason`, which the applicant sees. |
| `GET`, `POST /platform/restaurants/{id}/recoveries/`, `POST .../{id}/cancel/` **(exist)** | Recover ownership. Platform Owner only. Starting needs a recent password. |
| `GET /platform/restaurants/`, `.../{id}/` **(exist)** | Restaurant accounts. Needs `platform.restaurant.view`. |
| `POST /platform/restaurants/{id}/suspend/`, `.../reinstate/` **(exist)** | Suspending needs a `reason`. Needs `platform.restaurant.manage`. |
| `GET`, `POST /platform/staff/` **(exist)** | List staff; appoint someone who already has an account, with `email`, `role` and `permissions`. Owner only. |
| `PUT /platform/staff/{id}/` **(exists)** | Replace role and permissions. Owner only. |
| `POST /platform/staff/{id}/remove/` **(exists)** | Remove from staff. Owner only. |
| `GET /platform/audit-log/` **(exists)** | Platform events, newest first. Filter by `action`, `actor_id` or `target_id`. Needs `platform.audit.view`. |
| `GET`, `PUT /platform/settings/` **(exist)** | How long audit records are kept. Owner only. |
| `GET /platform/plans/`, `POST .../add/`, `PUT .../{id}/`, `POST .../{id}/remove/` **(exist)** | What restaurants may use. Changing needs `platform.settings.manage`. |
| `POST /platform/restaurants/{id}/plan/` **(exists)** | Put a restaurant on a plan, or on none |
| `GET /platform/system/` **(exists)** | Whether the worker, Redis, the daily cleanup and the disk are well. Needs `platform.settings.manage`. |
| `GET /platform/analytics/` **(exists)** | Counts of the whole platform up to yesterday. Needs `platform.analytics.view`. |
| `GET`, `POST /platform/support/` **(exist)** | Tickets of every restaurant; open one after a call. Needs `platform.support.handle`. |
| `/platform/support/{restaurant}/{ticket}/`, with `reply/`, `close/`, `access/`, `access/{id}/end/` **(exist)** | One ticket; ask the owners for access, and give it back |
| `POST .../access/issue/` **(exists)** | Access without an owner's approval. Platform Owner only, with a recent password. |

### Restaurant management

| Path | Purpose | Phase |
|---|---|---|
| `GET {r}/` **(exists)** | Restaurant details | 1 |
| `GET {r}/branches/` **(exists)** | Branches the member may work at | 1 |
| `GET {b}/` **(exists)** | One branch | 1 |
| `GET`, `PUT {r}/settings/`, `POST {r}/branches/`, `PUT {b}/` **(exist)** | Restaurant and branch settings. Owner only. | 2 |
| `GET {r}/owners/` **(exists)** | Owners, and ownership changes that are under way | 1 |
| `POST {r}/owners/invite/`, `.../transfer/`, `.../{id}/remove/` **(exist)** | Ask for a change. Needs a recent password and the restaurant's name. | 1 |
| `POST {r}/owners/changes/{id}/cancel/` **(exists)** | Stop a change, including a recovery | 1 |
| `GET`, `POST {r}/exports/` **(exist)** | The owner's own exports; ask for a new one | 1 |
| `GET {r}/exports/{id}/download/` **(exists)** | Download as ZIP, for 24 hours. Needs a recent password. | 1 |
| `GET {r}/access/` **(exists)** | The signed-in member's own permissions, per branch | 1 |
| `GET {r}/permissions/` **(exists)** | Every permission a role can contain, by module | 1 |
| `GET`, `POST {r}/roles/` **(exist)** | List and create roles | 1 |
| `PUT {r}/roles/{id}/`, `POST .../remove/` **(exist)** | Change or delete a role. One in use cannot be deleted. | 1 |
| `GET`, `POST {r}/members/` **(exist)** | List members; invite someone by email with one or more roles | 1 |
| `GET {r}/members/{id}/` **(exists)** | One member | 1 |
| `POST .../suspend/`, `.../reinstate/`, `.../remove/` **(exist)** | `remove` also cancels an invitation | 1 |
| `POST .../roles/`, `.../roles/{id}/remove/` **(exist)** | Give a role at a branch, or take it away | 1 |
| `POST .../overrides/`, `.../overrides/{id}/remove/` **(exist)** | Allow or deny one permission for one person | 1 |
| `GET {r}/audit-log/` **(exists)** | This restaurant's own events. Same filters as the platform log, without addresses. | 1 |
| `{r}/menu/categories/`, `{r}/menu/items/` **(exist)** | Menu, with `.../{id}/remove/`, `.../items/{id}/image/` and `.../categories/order/` | 2 |
| `{b}/menu/`, `{b}/menu/items/{id}/availability/`, `.../price/` **(exist)** | What a branch sells, and its own prices | 2 |
| `{b}/floors/`, `{b}/tables/`, `{b}/tables/{id}/qr/`, `.../cleaning/` **(exist)** | Tables and QR codes | 2 |
| `{b}/sessions/`, with `.../{id}/orders/`, `close/`, `transfer/`, `waiter/` **(exist)** | Visits, and what staff do with them | 3 |
| `{b}/orders/`, `{b}/order-items/{id}/` **(exist)** | All orders; serve, cancel, change, set priority | 3 |
| `{b}/kitchen/` **(exists)** | Open orders, with `orders/{id}/accept/`, `start/`, `ready/` and `items/{id}/ready/`, `undo/` | 3 |
| `{b}/waiter-calls/`, `{b}/waiters/`, `{b}/today/` **(exist)** | Calls, who can be assigned, and how the day is going | 3 |
| `{b}/sessions/{id}/bills/` **(exists)** | A party's bills and what is on none yet; make a bill | 4 |
| `{b}/bills/{id}/`, with `void/`, `reductions/`, `payments/` **(exist)** | One bill, discounts and codes, record cash or card | 4 |
| `{b}/payments/{id}/refund/` **(exists)** | Record money given back | 4 |
| `{r}/billing-settings/` **(exists)** | Tax, service charge, receipts. Owner only. | 4 |
| `{r}/discounts/`, `{r}/coupons/`, `{b}/discounts/` **(exist)** | Manage promotions; which ones staff may use | 4 |
| `{r}/ingredients/`, `{r}/suppliers/`, `{r}/recipes/{item}/` **(exist)** | Shared by every branch | 5 |
| `{b}/stock/`, with `movements/`, `{ingredient}/change/`, `{ingredient}/limit/` **(exist)** | What is on the shelf, counts and losses, warnings | 5 |
| `{b}/purchases/`, with `options/`, `{id}/receive/`, `{id}/cancel/` **(exist)** | Purchases. Receiving puts the goods into stock. | 5 |
| `{b}/shifts/`, `{b}/tasks/`, `{b}/expenses/` **(exist)** | Plan shifts (`first` and `last` choose the days), tasks, expenses | 5 |
| `{b}/my-day/`, with `shifts/{id}/clock/`, `tasks/{id}/done/` **(exist)** | One's own shifts and tasks | 5 |
| `{b}/shift-reports/`, `{b}/shift-reports/{day}/` **(exist)** | Close a business day. `today` works as a day. | 5 |
| `{r}/payroll/`, with `{member}/salary/`, `{member}/payments/` **(exist)** | Pay | 5 |
| `{b}/colleagues/`, `{r}/notifications/` **(exist)** | Names of those who work here; one's own notices | 5 |
| `{b}/reservations/`, with `{id}/step/` **(exist)** | Reservations from today on, or of chosen days; confirm, decline, cancel, seat, missed | 6 |
| `{r}/reservations/waiting/` **(exists)** | At which branches guests wait for an answer | 6 |
| `{r}/reviews/`, `{r}/complaints/` **(exist)** | Those of every branch where one may handle them. `id` gives a single one, and `resolved` filters complaints. | 6 |
| `{b}/reviews/`, with `{id}/answer/` **(exist)** | Reviews of one branch; reply or hide one | 6 |
| `{b}/complaints/`, `{b}/complaints/{id}/` **(exist)** | Complaints at one branch, who handles them, and the answer to the guest | 6 |
| `{r}/loyalty/`, with `{customer}/adjust/` **(exist)** | Rules for points, who has how many, and corrections | 6 |
| `{r}/conversations/` **(exists)** | The inbox: conversations with guests at every branch where one may answer | 6 |
| `{b}/conversations/`, with `{id}/reply/`, `take/`, `close/` **(exist)** | Conversations with guests at one branch | 6 |
| `{r}/chat-settings/`, `{r}/chatbot-rules/` **(exist)** | The chatbot | 6 |
| `{r}/team-chat/` **(exists)** | Staff among themselves. `branch_id` chooses a room. | 6 |
| `{r}/support/`, with `{id}/reply/`, `close/` **(exist)** | Ask the platform for help | 6 |
| `{r}/support-access/`, with `{id}/approve/`, `refuse/`, `end/` **(exist)** | Who of the platform may look. Owner only. Approving needs a recent password. | 6 |
| `{b}/layouts/` **(exists)** | The plans in use, one per floor | 7 |
| `{b}/floors/{id}/layouts/`, with `{id}/`, `activate/`, `remove/` **(exist)** | Draw plans. A change names the `version` it is based on. | 7 |
| `GET`, `PUT {r}/site/`, `POST {r}/site/images/` **(exist)** | Colours and sections of the public page, also with a `version`. Saving publishes. | 7 |
| `{r}/reports/finance/`, `{r}/reports/staff/` **(exist)** | What came in and went out, and what each person did. `first`, `last` and perhaps `branch_id`. Only branches where one holds the permission. | 8 |

### Public ordering

| Path | Purpose | Phase |
|---|---|---|
| `GET /public/` **(exists)** | Restaurants that chose to be listed. Search with `q`. | 2 |
| `GET /public/{slug}/`, `.../menu/?branch=`, `.../tables/{token}/` **(exist)** | Restaurant page with its colours and sections, a branch's menu, and the table of a QR code | 2 |
| `GET /discover/`, `GET /discover/home/` **(exist)** | Search listed restaurants by words, city, cuisine, distance, opening hours or pickup; and what the start page shows | 3 |
| `POST /public/{slug}/sessions/` **(exists)** | Join a table with its QR token. Sets the guest's cookie. | 3 |
| `POST /public/{slug}/pickup/` **(exists)** | Begin an order to pick up. Needs an account. | 3 |
| `GET /public/{slug}/session/` **(exists)** | The visit: people, cart, orders. 410 once it has ended. | 3 |
| `/public/{slug}/cart/`, `POST .../orders/`, `.../order-items/{id}/` **(exist)** | Fill the shared cart, send it, change or cancel one's own dishes | 3 |
| `POST /public/{slug}/waiter-calls/` **(exists)** | Call a waiter, ask for the bill or for cleaning | 3 |
| `GET /account/visits/` **(exists)** | What the signed-in person ordered, everywhere | 3 |
| `GET`, `POST /public/{slug}/bills/` **(exist)** | The party's bills; make one for everyone (`all`) or for oneself (`mine`) | 4 |
| `POST /public/{slug}/bills/{id}/coupon/`, `.../payments/` **(exist)** | Use a code; start an online payment | 4 |
| `GET /public/{slug}/payments/{id}/` **(exists)** | What became of a payment. Asks the provider. | 4 |
| `GET /public/{slug}/receipts/{token}/` **(exists)** | A digital receipt, for whoever has its link | 4 |
| `POST /public/{slug}/reservations/`, `.../{id}/cancel/` **(exist)** | Ask for a table; cancel it. Needs an account. | 6 |
| `GET /public/{slug}/reviews/` **(exists)** | Reviews that are not hidden | 6 |
| `POST /public/{slug}/visits/{id}/review/`, `.../complaint/` **(exist)** | About one's own visit. A review once something was served, a complaint once something was ordered. | 6 |
| `POST /public/{slug}/bills/{id}/points/` **(exists)** | Pay a part with one's own points | 6 |
| `GET`, `POST /public/{slug}/chat/`, `POST .../chat/person/` **(exist)** | Talk to the chatbot; ask for a person | 6 |
| `GET /account/places/` **(exists)** | One's own points, reservations, reviews and complaints, everywhere | 6 |

### Payment providers (Phase 4)

There is no address that a provider calls. People return to the page `/r/{slug}/payment/{id}`, which asks `GET /public/{slug}/payments/{id}/`, and the server then asks the provider itself. Whatever the browser brings back is ignored.

`GET`, `POST /simulated-payments/{reference}/` **(exist)** belong to the pretend provider. They answer 404 unless the server allows simulated payments.

## 3. WebSockets

| Path | Who | Events | Phase |
|---|---|---|---|
| `/ws/health/` **(exists)** | Public | One test message, then closes | 0 |
| `/ws/restaurants/{id}/branches/{id}/` **(exists)** | Staff | Orders, kitchen, tables, waiter calls, team chat and notices, according to permission, and conversations of every branch where one may answer | 3, 6 |
| `/ws/public/{slug}/chat/` **(exists)** | A visitor | Their own conversation, until it ends | 6 |
| `/ws/public/{slug}/session/` **(exists)** | Guests at a table | Their own cart, orders and bill | 3 |

Event format:

```json
{ "type": "order.updated", "id": "0197...", "version": 4 }
```

Guest tokens are sent in a cookie, never in the socket's URL, because URLs end up in server logs.

The server closes a socket with the code 4403 when the person may not listen (any more), and 4410 when a guest's visit has ended. Browsers do not reconnect after these. Access is checked again at every change of roles, and once a minute.
