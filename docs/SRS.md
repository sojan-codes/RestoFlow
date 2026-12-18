# Software Requirements Specification

Each requirement has an ID so code, tests and commits can refer to it. The last column is the roadmap phase that delivers it (see [ROADMAP.md](ROADMAP.md)). [PROGRESS.md](../PROGRESS.md) says what is built so far.

## 1. Purpose and scope

The platform lets restaurants run their daily work in a web browser: menus, tables, orders, kitchen, payments, staff, stock and reports. Restaurants apply to join and are approved by the platform's operators. The same software can also be installed by a single restaurant for its own use.

It is a website. Desktop and native mobile apps are out of scope, and so are paid AI services.

## 2. Terms

- **Platform**: the shared installation and the people who operate it.
- **Restaurant**: one tenant. Its data is never visible to another restaurant.
- **Branch**: one physical location of a restaurant. Every restaurant has at least one.
- **Member**: a person who works at a restaurant, including its owner.
- **Guest**: a customer without an account.
- **Table session**: one party's visit to a table, from seating to leaving. It may contain several orders.

## 3. Users

- **Platform:** Platform Owner, Platform Administrator, Support Staff
- **Restaurant:** Restaurant Owner, Manager, employees with custom roles
- **Public:** guest, registered customer, restaurant applicant

[PERMISSIONS.md](PERMISSIONS.md) defines what each may do.

## 4. Functional requirements

### Accounts and platform administration

| ID | Requirement | Phase |
|---|---|---|
| ACC-1 | People sign in with email and password, sign out, and reset a forgotten password. | 1 |
| ACC-2 | One account can belong to several restaurants, with different access in each. | 1 |
| ACC-3 | Anyone can create an account by confirming an email address. An account alone gives no access to any restaurant. | 1 |
| PLT-1 | The Platform Owner manages administrators and support staff and the permissions of each. | 1 |
| PLT-2 | The platform always keeps at least one active Platform Owner. | 1 |
| PLT-3 | Authorized staff approve, reject, suspend and reinstate restaurants. | 1 |
| PLT-4 | Support staff see restaurant data only through a limited, time-bound, logged grant. | 6 |
| PLT-5 | The Platform Owner manages platform-wide settings. | 1 |
| PLT-6 | Platform-wide analytics are available to the Owner and those they permit. | 8 |
| PLT-7 | Sensitive actions are recorded in an audit log that the application cannot edit. | 1 |
| PLT-9 | Audit records are kept for at least two years. The Platform Owner can set a longer period. Older records are archived securely. | 1, 9 |
| PLT-8 | Plans can limit branches and features per restaurant. | 9 |

### Registration

| ID | Requirement | Phase |
|---|---|---|
| REG-1 | Anyone can submit a restaurant application through a public form. | 1 |
| REG-2 | An application is Pending, Approved or Rejected. An approved restaurant can later be Suspended. | 1 |
| REG-3 | Approval creates the restaurant, its first branch and its owner in one step. | 1 |
| REG-4 | Only approved, unsuspended restaurants can operate. Suspension blocks everyone at the restaurant, and its records are kept. | 1 |
| REG-5 | Applicants are told the decision, with a reason if rejected. | 1 |
| REG-6 | Owners can export their restaurant's data, also while it is suspended. Each export is logged, protected and deleted after a day. | 1 |
| REG-7 | Applicants confirm their email address and can follow the status of their application. | 1 |
| OWN-1 | A restaurant can have several owners. Owners add, transfer and remove ownership with password and email confirmation, and the new owner must accept. | 1 |
| OWN-2 | A Platform Owner can start the recovery of a restaurant whose owner lost access. It needs verified identity, waits 7 days, and can be stopped by a current owner. | 1 |

### Restaurant, branches and staff

| ID | Requirement | Phase |
|---|---|---|
| RST-1 | Owners manage all their branches from one dashboard. | 2 |
| RST-2 | Tables, stock, staff assignments and operations belong to a branch. | 2 |
| STF-1 | Owners create managers, and define roles and permissions. | 1 |
| STF-2 | Managers create employee profiles and assign roles within the owner's limits. | 1 |
| STF-3 | No one can grant a permission they do not hold themselves. | 1 |
| STF-4 | Owners can override any member's permissions. | 1 |
| STF-5 | Waiter, Cashier, Chef, Receptionist and Kitchen staff roles are provided and can be changed or added to. | 1 |
| STF-9 | Owners, and managers they allow, can review their own restaurant's audit log. | 1 |
| STF-6 | Managers plan shifts and assign tasks. | 5 |
| STF-7 | Owners manage salaries and see employee performance reports. | 5, 8 |
| STF-8 | Managers produce daily shift reports. | 5 |

### Menu, tables and public website

| ID | Requirement | Phase |
|---|---|---|
| MNU-1 | Menus have categories, items, images, descriptions and prices. | 2 |
| MNU-2 | Items offer customization options, with limits and price changes. | 2 |
| MNU-3 | Staff can mark an item unavailable at their branch at once. | 2 |
| TBL-1 | Each table has its own QR code, which can be replaced if misused. | 2 |
| TBL-2 | Table occupancy and cleaning status are shown live. | 3 |
| WEB-1 | Each restaurant has a public page and menu. | 2 |
| WEB-4 | The public website is a marketplace. Guests find restaurants and dishes by name, city, kind of food, distance and opening hours. Owners choose whether to be listed. | 3 |
| WEB-2 | Owners set branding: logo, colours and images. | 7 |
| WEB-3 | Owners build their site from a set of configurable sections. | 7 |

### Ordering and kitchen

| ID | Requirement | Phase |
|---|---|---|
| ORD-1 | Guests order from a table's QR code without an account. Accounts are optional. | 3 |
| ORD-2 | The cart supports customizations and special instructions. | 3 |
| ORD-3 | The server calculates all prices; prices sent by a browser are ignored. | 3 |
| ORD-4 | Customers follow the progress of their order live. | 3 |
| ORD-5 | Customers can change or cancel an item until its preparation starts. | 3 |
| ORD-6 | Several people at a table can add to one shared order. | 3 |
| ORD-7 | Customers can call a waiter. | 3 |
| ORD-8 | Customers with an account can order ahead and pick up, where a branch offers it. | 3 |
| KIT-1 | The Kitchen Display System shows live orders by status and priority. | 3 |
| OPS-1 | Managers see live orders, set priority, assign waiters and move a party to another table. | 3 |

### Billing and payments

| ID | Requirement | Phase |
|---|---|---|
| PAY-1 | Bills can be split by item, equally, or by amount. | 4 |
| PAY-2 | Cash and card-terminal payments are recorded by staff. | 4 |
| PAY-3 | Online payments go through replaceable provider modules. A simulated provider, clearly labelled, shows the whole path. Real ones are added only if they are free or the project owner agrees. | 4 |
| PAY-4 | An online payment counts as paid only after the server confirms it with the provider. | 4 |
| PAY-5 | Repeated requests and callbacks never charge or credit twice. | 4 |
| PAY-6 | Every payment keeps a status history, including failures and expiry. | 4 |
| PAY-7 | Customers receive digital receipts. | 4 |
| PAY-8 | Owners create discounts and coupons. | 4 |

### Stock and finance

| ID | Requirement | Phase |
|---|---|---|
| INV-1 | Ingredient stock is tracked per branch, with every change recorded. | 5 |
| INV-2 | Recipes link menu items to ingredients, so sales reduce stock. | 5 |
| INV-3 | Low stock triggers a notification. | 5 |
| INV-4 | Suppliers and purchases are recorded. | 5 |
| FIN-1 | Expenses are recorded per branch. | 5 |
| FIN-2 | Reports cover revenue, expenses and profit, and compare branches and periods. | 8 |

### Customer relations and communication

| ID | Requirement | Phase |
|---|---|---|
| RSV-1 | Customers request reservations; staff manage them. | 6 |
| CRM-1 | Customers review their orders. | 6 |
| CRM-2 | Managers handle complaints through to resolution. | 6 |
| CRM-3 | Owners run a loyalty program. | 6 |
| CHT-1 | A rule-based chatbot answers from the restaurant's own data, with no paid AI service. | 6 |
| CHT-2 | Customers can reach a person; managers can take over from the chatbot. | 6 |
| CHT-3 | Conversations can be closed, keep their history, and send a configurable closing message. | 6 |
| CHT-4 | Staff have a team chat separate from customer conversations. | 6 |
| SUP-1 | Restaurants raise support requests with the platform. | 6 |

### Floor plans

| ID | Requirement | Phase |
|---|---|---|
| FLR-1 | Owners draw floor plans by dragging tables, chairs, walls, doors and other objects. | 7 |
| FLR-2 | A branch can have several floors and saved layouts. | 7 |
| FLR-3 | The same layout can be viewed in 3D. | 7 |
| FLR-4 | The floor plan shows live table occupancy. | 7 |

## 5. Non-functional requirements

| ID | Requirement |
|---|---|
| NFR-1 | **Isolation.** No request, socket, report, export or job can read or change another restaurant's data. Every tenant endpoint has a test that tries. |
| NFR-2 | **Authorization.** The backend decides. Hiding a button is never the control. |
| NFR-3 | **Correct money.** Money uses exact decimals, never floating point. Past orders and bills do not change when a menu price does. |
| NFR-4 | **Responsiveness.** Target: a new order appears in the kitchen within 2 seconds. To be measured in Phase 3. |
| NFR-5 | **Recovery.** After losing its connection, a screen catches up by itself. |
| NFR-6 | **Accessibility.** Public pages aim for WCAG 2.2 AA and work on small phones. |
| NFR-7 | **Languages.** Interface text is kept translatable. English comes first; Nepali is expected later. |
| NFR-8 | **Cost.** Only free, open-source dependencies. Payment providers may charge merchant fees. |
| NFR-9 | **Portability.** A single restaurant can run its own copy from the same code. |

## 6. Decisions and assumptions

Decided by the project owner:

- The licence is MIT.
- The launch market is Nepal: NPR and Asia/Kathmandu are the defaults, and both can be changed per restaurant or branch.
- Nepal's tax and invoice rules will be settled before billing is built. Until then, the billing design stays flexible.

Assumed, so please correct any that are wrong:

- Each restaurant uses one currency across its branches.
- A menu belongs to the restaurant. Branches can override price and availability.
- Delivery to customers' homes is not in the brief, so it is not planned.
- Card payments are taken on a separate terminal and recorded by staff. The platform never handles card numbers.
