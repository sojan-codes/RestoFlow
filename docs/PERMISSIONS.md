# Permissions

Built so far: sign-in, platform staff and their permissions, membership, owners, limiting employees to their branches, suspension, and the deny-by-default API. Roles, permissions and overrides *inside* a restaurant are still planned for Phase 1.

Until roles exist, any active member can read their restaurant's basic details and the branches they are assigned to. There is no endpoint that changes anything.

## 1. Two separate systems

| | Platform | Restaurant |
|---|---|---|
| Who | People who operate the platform | People who work at one restaurant |
| Stored in | `platform_staff` | `membership`, `role` |
| Gives access to | Applications, accounts, settings, support | That restaurant's operations only |

Holding one gives nothing in the other. A person can hold both.

Permissions are fixed names in the code, such as `menu.edit`. Roles are data: each restaurant decides which permissions its roles contain. Code always checks a permission, never a role name, so custom roles work everywhere.

## 2. Platform level

| Permission | Owner | Administrator | Support |
|---|---|---|---|
| `platform.staff.manage` | Always | Never | Never |
| `platform.settings.manage` | Always | Never | Never |
| `platform.application.review` | Always | If granted | Never |
| `platform.restaurant.view` | Always | If granted | If granted |
| `platform.restaurant.manage` (edit, suspend, reinstate) | Always | If granted | Never |
| `platform.analytics.view` | Always | If granted | Never |
| `platform.audit.view` | Always | If granted | Never |
| `platform.support.handle` | Always | If granted | If granted |

- Only a Platform Owner can appoint, change or remove administrators and support staff.
- Nothing is given automatically. A new administrator or support member has only the permissions the Owner names.
- "Never" is enforced in code, so a mistaken grant has no effect.
- Access is looked up on every request, so a change or removal applies at once.
- Removed staff keep their account but lose every permission. If they return, they start from none.
- Owners cannot be appointed, changed or removed through the API. The first is created on the server with `manage.py create_platform_owner`. Adding another, for example when an Owner has lost access, needs the extra option `--allow-additional`.

Permissions for applications, analytics, settings and support requests can already be assigned, but do nothing until those features exist.

### Access to a restaurant's data

`platform.restaurant.view` covers account details: name, status, contacts, plan. It does not include orders, customers, staff or finances. Today it shows the name, web address, status and creation date.

`platform.audit.view` covers platform events: sign-ins by anyone, work by platform staff, and outsiders trying to open a restaurant. It includes email and IP addresses. It does not include events inside a restaurant.

To see operational data, platform staff need a support access grant (Phase 6, not built). Until then, nobody on the platform can see it. A grant is:

- for one restaurant and named areas, read-only unless stated otherwise;
- approved by the Restaurant Owner, or issued by the Platform Owner when that is not possible;
- time-limited, with a written reason;
- recorded in the audit log and visible to the Restaurant Owner.

## 3. Restaurant level

Permissions a role may contain:

| Area | Permissions |
|---|---|
| Restaurant | `restaurant.settings`*, `branch.manage`*, `payment_provider.manage`*, `audit.view` |
| Staff | `staff.view`, `staff.manage`, `role.manage`, `shift.manage`, `task.manage`, `salary.manage` |
| Menu | `menu.edit`, `menu.availability` |
| Tables | `table.view`, `table.manage`, `table.status`, `floor.edit` |
| Orders | `order.view`, `order.create`, `order.update`, `order.prioritize`, `order.cancel`, `order.assign`, `order.transfer` |
| Kitchen | `kitchen.view`, `kitchen.update` |
| Billing | `bill.view`, `bill.manage`, `payment.record`, `refund.create`, `discount.apply`, `discount.manage` |
| Stock | `stock.view`, `stock.adjust`, `supplier.manage`, `purchase.manage` |
| Customers | `reservation.manage`, `complaint.manage`, `review.manage`, `conversation.handle`, `conversation.takeover`, `loyalty.manage` |
| Website | `site.edit` |
| Finance | `expense.manage`, `report.shift`, `report.finance`, `report.staff` |

\* Owner only: cannot be given to a role.

Every active member can use team chat and see their own shifts and tasks.

### Starting roles

Copied into each new restaurant, then fully editable by its owner.

| Role | Tier | Starts with |
|---|---|---|
| Manager | manager | Everything except owner-only, `salary.manage`, `report.finance`, `discount.manage` and `loyalty.manage` |
| Waiter | employee | `table.view`, `table.status`, `order.view`, `order.create`, `order.update`, `bill.view` |
| Cashier | employee | `order.view`, `bill.view`, `bill.manage`, `payment.record`, `discount.apply` |
| Chef | employee | `kitchen.view`, `kitchen.update`, `menu.availability`, `stock.view` |
| Kitchen staff | employee | `kitchen.view`, `kitchen.update` |
| Receptionist | employee | `table.view`, `table.status`, `reservation.manage`, `order.view` |

## 4. Working out what someone may do

For a member at a branch:

1. If the restaurant or the membership is not active: nothing. The one exception is that the owner of a suspended restaurant can export its data.
2. If the member is an owner: everything. Overrides do not apply to owners.
3. Otherwise, add together the permissions of roles assigned for that branch or for all branches.
4. Add their "allow" overrides.
5. Remove their "deny" overrides. Deny always wins.

A person may be a waiter at one branch and a cashier at another.

## 5. Who may change whose access

Owners may change anyone's access, with one limit: the last active owner must remain.

Anyone else needs `staff.manage` (or `role.manage` to edit roles), and **all** of these must hold:

1. **Not themselves.** Nobody changes their own roles or overrides.
2. **Only downwards.** They can manage employee-tier members, never managers or owners.
3. **Only their branches.** They must hold the permission at every branch the change affects. Only someone with all-branch access can assign a role for all branches.
4. **Only what they may pass on.** Every permission involved must be one they hold at that branch *and* one the owner marked as delegable for their role.
5. **The whole role counts.** Assigning or editing a role is checked against all its permissions, not just the changed ones. Editing it also requires authority over everyone who holds it.

The check runs inside the same transaction as the change, with the affected rows locked, so two requests at once cannot slip past it.

If a manager later loses a permission, employees they granted it to keep it. The owner sees those grants in the manager's history and can remove them.

## 6. Guests and customers

Guests have no permissions. A random token ties them to one table session or one order, and lets them do only what that page offers. Scanning a QR code shows the menu; it does not reveal other people's past orders at that table.

## 7. How this is enforced

- Every API endpoint requires sign-in unless it is listed in `tests/test_api_defaults.py`.
- Every route that names a restaurant must use `TenantAPIView`, and every route that names a branch must use `BranchAPIView`. A test fails otherwise.
- Every tenant endpoint will declare the permission it needs, and a test will fail if one does not (Phase 1, step 4).
- Denied inside your own restaurant: 403. Anything belonging to another restaurant: 404.
- WebSocket connections use the same checks as the API.
- The frontend receives the member's permissions only to decide what to show.

## 8. Branch rules for new code

PostgreSQL separates restaurants, but **not** branches. Branch limits exist only where the code applies them, so every new feature must:

- **API:** use `BranchAPIView` when the URL names a branch. When it does not, such as a list across branches, filter by `access.branch_ids`. A branch ID in the request body must be checked with `access.can_access_branch()`.
- **WebSockets:** resolve access on connecting, join only groups for branches the member may access, and close the socket when their access, the restaurant or their session ends.
- **Background jobs:** take the restaurant and branch IDs as arguments, open `tenant_context()`, and check that the restaurant is still active. If the job acts for a person, check their access again when it runs, since it may have changed after the job was queued.
- **Database:** include `branch_id` in the composite foreign key when both rows must belong to the same branch.
- **Tests:** try each endpoint, socket and job as an employee of another branch of the same restaurant.

Only the API part has code today. There are no restaurant-level sockets or jobs yet.

## 9. Tests required in Phase 1

- A member of restaurant A gets 404 for every endpoint of restaurant B.
- A manager cannot raise their own access, edit another manager, or pass on a permission that is missing, not delegable, or held only at another branch.
- A deny override beats any role.
- An owner can undo any change a manager makes.
- Suspending a member or restaurant takes effect on the next request and closes open sockets.
- The last owner cannot be removed, even by two requests at once.
