# Permissions

Everything here is built, except where a section says otherwise. Many permissions already have a name and can be put in roles, but do nothing until the feature they protect exists.

Any active member can read their restaurant's basic details, the branches where they work, and their own permissions.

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
| `platform.support.issue` | Always | Never | Never |
| `platform.ownership.recover` | Always | Never | Never |

- Only a Platform Owner can appoint, change or remove administrators and support staff.
- Nothing is given automatically. A new administrator or support member has only the permissions the Owner names.
- "Never" is enforced in code, so a mistaken grant has no effect.
- Access is looked up on every request, so a change or removal applies at once.
- Removed staff keep their account but lose every permission. If they return, they start from none.
- Owners cannot be appointed, changed or removed through the API. The first is created on the server with `manage.py create_platform_owner`. Adding another, for example when an Owner has lost access, needs the extra option `--allow-additional`.

`platform.analytics.view` shows counts of the whole platform. It names no restaurant and shows no money.

Nobody but a Platform Owner can decide on an application sent with their own email address.

### Access to a restaurant's data

`platform.restaurant.view` covers account details: name, status, contacts, plan. It does not include orders, customers, staff or finances. Today it shows the name, web address, status and creation date.

`platform.audit.view` covers platform events: sign-ins by anyone, work by platform staff, and outsiders trying to open a restaurant. It includes email and IP addresses. It does not include events inside a restaurant.

To see operational data, someone with `platform.support.handle` also needs a support access grant, for a support ticket of that restaurant. A grant is:

- for one person, one restaurant and named areas (orders, bills, stock, staff), and only for looking;
- approved by the Restaurant Owner, or issued by the Platform Owner when that is not possible;
- limited to 72 hours at most, with a written reason, and either side can end it at any time;
- recorded in the audit log of the restaurant, with each page that was opened (once an hour each);
- checked again on every request, so ending it works at once.

With a grant, someone also sees what any member sees to find their way: names of branches, the menu, and their own rights. Notices and the team chat stay closed. The code is in `apps/support/access.py`.

## 3. Restaurant level

Permissions a role may contain:

| Area | Permissions |
|---|---|
| Restaurant | `restaurant.settings`*, `branch.manage`*, `payment_provider.manage`*, `ownership.manage`*, `data.export`*, `audit.view` |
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

`staff.manage`, `role.manage` and `audit.view` can be given only to manager roles. Otherwise two employees could change each other's access.

Every active member can use team chat and see their own shifts and tasks.

### Starting roles

Copied into each new restaurant, then fully editable by its owner.

| Role | Tier | Starts with |
|---|---|---|
| Manager | manager | Everything except owner-only, `audit.view`, `salary.manage`, `report.finance`, `discount.manage` and `loyalty.manage`. May pass on the permissions of the five roles below. |
| Waiter | employee | `table.view`, `table.status`, `order.view`, `order.create`, `order.update`, `bill.view` |
| Cashier | employee | `order.view`, `bill.view`, `bill.manage`, `payment.record`, `discount.apply` |
| Chef | employee | `kitchen.view`, `kitchen.update`, `menu.availability`, `stock.view` |
| Kitchen staff | employee | `kitchen.view`, `kitchen.update` |
| Receptionist | employee | `table.view`, `table.status`, `reservation.manage`, `order.view` |

## 4. Working out what someone may do

For a member at a branch:

1. If the restaurant or the membership is not active: nothing. The one exception is that the owner of a suspended restaurant can export its data.
2. If the member is an owner: everything. Overrides do not apply to owners.
3. Otherwise, take the roles they hold at that branch or at every branch. If there are none: nothing.
4. Add together the permissions of those roles, then their "allow" overrides.
5. Remove their "deny" overrides. Deny always wins.
6. Remove anything a role of that kind may never contain.

A person may be a waiter at one branch and a cashier at another, or a manager at one and a waiter at another. An "allow" override never opens a branch where the person has no role.

Some things concern the whole restaurant, such as defining roles or reading the audit log. They need the permission at **every** branch: through a role held at every branch, and not denied at any.

## 5. Who may change whose access

### Owners

Owners may define any role, and give, change or remove any manager's or employee's access. They cannot use this to change another owner's access or their own. Ownership has its own rules, in [OWNERSHIP.md](OWNERSHIP.md).

### Everyone else

Others need `staff.manage` to change people, or `role.manage` to change roles, and **all** of these must hold:

1. **Not themselves.** Nobody changes their own roles or overrides.
2. **Only downwards.** They can manage employees, never owners or anyone who is a manager at any branch. Only an owner can appoint a manager.
3. **Only their branches.** They must hold `staff.manage` at every branch the change affects. Suspending or removing someone affects all of that person's branches.
4. **Only what they may pass on.** Whatever they give must be something they hold there *and* an owner has marked as passable ("may give") in their role. Lifting a denial and reinstating someone count as giving. Taking something away needs only rule 3.
5. **The whole role counts.** Assigning or editing a role is checked against everything in it, before and after the change. Editing also needs authority over everyone who holds it.
6. **An owner's decision stands.** Only an owner can undo a suspension or override made by an owner, or remove a person who has one.

Each change first locks the restaurant's access settings and looks up the acting person's access again. So two requests at once cannot slip past a rule, and power that was just taken away no longer counts.

### Good to know

- If a manager later loses a permission, employees they gave it to keep it. The owner sees those changes in the audit log.
- Changing a role changes everyone who holds it, at once.
- A removed person can be invited again by any manager with the authority. They start with nothing but the new role. To keep someone out, suspend them instead of removing them.
- A pending invitation stays valid for 7 days, even if the person who sent it leaves. Owners see invitations in the member list and can cancel them.
- An "allow" override for every branch also applies at branches the person is given later.

### Joining

Owners and managers invite people by email, with at least one role. The person accepts while signed in to the account with that address. Until then, the invitation gives nothing.

## 6. Guests and customers

Guests have no permissions. A random token ties them to one table session or one order, and lets them do only what that page offers. Scanning a QR code shows the menu; it does not reveal other people's past orders at that table.

## 7. How this is enforced

- Every API endpoint requires sign-in unless it is listed in `tests/test_api_defaults.py`.
- Every route that names a restaurant must use `TenantAPIView`, and every route that names a branch must use `BranchAPIView`. A test fails otherwise.
- Every tenant endpoint names the permission each of its methods needs. Without one, even the owner is refused, and a test fails.
- Denied inside your own restaurant: 403. Anything belonging to another restaurant: 404.
- WebSocket connections use the same checks as the API.
- The frontend receives the member's permissions, from `GET .../access/`, only to decide what to show.

## 8. Branch rules for new code

PostgreSQL separates restaurants, but **not** branches. Branch limits exist only where the code applies them, so every new feature must:

- **API:** use `BranchAPIView` when the URL names a branch. It checks the permission at that branch. When the URL does not, such as a list across branches, set `any_branch` and limit the result to `access.branches_with(permission)`. A branch ID in the request body must be checked with `access.has(permission, branch_id)`.
- **WebSockets:** resolve access on connecting, join only groups for branches the member may access, and close the socket when their access, the restaurant or their session ends.
- **Background jobs:** take the restaurant and branch IDs as arguments, open `tenant_context()`, and check that the restaurant is still active. If the job acts for a person, check their access again when it runs, since it may have changed after the job was queued.
- **Database:** include `branch_id` in the composite foreign key when both rows must belong to the same branch.
- **Tests:** try each endpoint, socket and job as an employee of another branch of the same restaurant.

The API and socket rules have code and tests, in `tests/test_every_endpoint.py` and `tests/test_orders.py`.

## 9. What the tests prove

Most are in `tests/test_restaurant_access.py`. Each attempt to gain power also checks that no access setting changed.

- A member of restaurant A gets 404 for every endpoint of restaurant B.
- A manager cannot raise their own access, edit another manager, or pass on a permission that is missing, not passable, or held only at another branch.
- A deny override beats any role.
- An owner can undo any change a manager makes.
- Suspending a member or restaurant takes effect on the next request. Open sockets are closed at once.
- No owner can be changed through the staff endpoints, and the last owner can never be removed.
- Nobody but the right people can complete any step of an ownership change.
- Power taken away while a request is running no longer counts.
