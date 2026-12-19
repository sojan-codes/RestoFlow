# Database design

The tables marked **(exists)** are built. The rest is the plan, built phase by phase through migrations. Columns may be refined when each phase is built; the conventions and isolation rules should not change without a recorded decision.

## 1. Conventions

- **Primary keys** are UUIDv7: hard to guess and quick to index. They reveal roughly when a row was created, so anything used as a secret (QR codes, order tracking links) has its own random token.
- **Tenant tables** all have a required `restaurant_id`. Tables marked **(B)** below also have a required `branch_id`.
- **Money** is `numeric(12,2)`. Currency is set on the restaurant and copied onto bills and payments. Stock quantities are `numeric(12,3)`.
- **Time** is stored in UTC. Each branch has a timezone, used to work out its business day.
- **History is copied, not linked.** Order items keep the name and price at the time of ordering.
- **Ledgers are add-only.** Set `append_only = True` on the model, and the migration adds a trigger that refuses changes. Stock, loyalty points and payment events are corrected with a new entry, never an edit.
- **Deletion.** Anything that appears in past orders or finances is archived, not deleted.
- **Statuses** are text columns with a check constraint.

## 2. Isolation rules for every tenant table

Each tenant table must have all of these. `tests/test_tenant_schema.py` inspects the real database and fails if any is missing.

Every tenant table must also be listed in `apps/exports/content.py`, as exported or with the reason why not.

To add one: inherit from `TenantModel`, or from `BranchModel` for tables marked (B), and declare links to other tenant tables with `db_constraint=False`. Our `makemigrations` then adds `EnableTenantIsolation` and `AddTenantForeignKey` by itself. A link between two (B) tables also includes `branch_id`, so both rows must belong to the same branch.

1. Row-level security, enabled and *forced*, so that it also applies to the role that owns the table:

```sql
ALTER TABLE menu_item ENABLE ROW LEVEL SECURITY;
ALTER TABLE menu_item FORCE ROW LEVEL SECURITY;
CREATE POLICY tenant ON menu_item
  USING (restaurant_id = NULLIF(current_setting('app.restaurant_id', true), '')::uuid)
  WITH CHECK (restaurant_id = NULLIF(current_setting('app.restaurant_id', true), '')::uuid);
```

`NULLIF` matters: after a transaction ends, PostgreSQL resets the setting to an empty string, which cannot be converted to a UUID.

2. A unique constraint on `(restaurant_id, id)`, so other tables can refer to both columns.

3. Composite foreign keys to other tenant tables:

```sql
FOREIGN KEY (restaurant_id, category_id) REFERENCES menu_category (restaurant_id, id)
```

For optional links, use `ON DELETE SET NULL (category_id)`, which clears only that column. A plain `SET NULL` would try to clear `restaurant_id` too.

Three tables have an extra policy. On `membership` and `customer`, a person may read their own rows at every restaurant, so the app can list where they work or ate. On `support_ticket`, active platform staff may read every row, to find who asked for help. These policies are read-only, and switch themselves off whenever a restaurant is set. The test above lists them explicitly, so no other can be added unnoticed.

Platform reports do not read across restaurants either. A nightly job visits one restaurant after the other and stores only sums for the whole platform (decision D40).

### The restaurant table

`restaurant` has its own policies. Anyone can read it, because a restaurant must be found before its context can be opened. A row can be created or changed only in that restaurant's own context, and never deleted. So it may hold only details that can be public: name, slug, status and currency. Contact, tax and similar details belong in a tenant table.

Platform tables, such as applications, will be protected by application permissions.

## 3. Core relationships

### Identity, tenancy and access

```mermaid
erDiagram
  USER ||--o| PLATFORM_STAFF : "may be"
  USER ||--o{ MEMBERSHIP : has
  RESTAURANT_APPLICATION |o--o| RESTAURANT : creates
  RESTAURANT ||--|{ BRANCH : has
  RESTAURANT ||--o{ MEMBERSHIP : employs
  RESTAURANT ||--o{ ROLE : defines
  ROLE ||--o{ ROLE_PERMISSION : grants
  MEMBERSHIP ||--o{ BRANCH_ASSIGNMENT : holds
  ROLE ||--o{ BRANCH_ASSIGNMENT : "assigned by"
  BRANCH |o--o{ BRANCH_ASSIGNMENT : "limited to"
  MEMBERSHIP ||--o{ PERMISSION_OVERRIDE : "adjusted by"
```

### Menu, ordering and payment

```mermaid
erDiagram
  MENU_CATEGORY ||--o{ MENU_ITEM : contains
  MENU_ITEM ||--o{ OPTION_GROUP : offers
  OPTION_GROUP ||--|{ OPTION : contains
  DINING_TABLE ||--o{ TABLE_SESSION : hosts
  TABLE_SESSION ||--o{ ORDER : includes
  ORDER ||--|{ ORDER_ITEM : contains
  MENU_ITEM |o--o{ ORDER_ITEM : "copied into"
  ORDER_ITEM ||--o{ ORDER_ITEM_OPTION : with
  TABLE_SESSION |o--o{ BILL : "paid by"
  BILL ||--|{ BILL_LINE : lists
  ORDER_ITEM ||--o{ BILL_LINE : "charged on"
  BILL ||--o{ PAYMENT : "settled by"
  PAYMENT ||--o{ PAYMENT_EVENT : records
```

## 4. Tables

### Identity and platform (not tenant tables)

| Table | Main columns and rules |
|---|---|
| `user` **(exists)** | `email` (unique, forced to lowercase), `full_name`, `password` (Argon2), `is_active` |
| `rate_limit` **(exists)** | `key` (a keyed hash, so no email or address is stored), `count`, `resets_at` |
| Sessions and jobs **(exist)** | Managed by Django and `django-tasks-db` |
| `platform_staff` **(exists)** | `user_id` unique, `role` (owner, admin, support), `is_active` |
| `platform_staff_permission` **(exists)** | `staff_id`, `permission`; unique together |
| `platform_settings` **(exists)** | A single row. `audit_retention_months` (24 to 120), `last_housekeeping_at`. |
| `restaurant_application` **(exists)** | Applicant and restaurant details, `status` (unconfirmed, pending, approved, rejected), `reason`, `decided_by`, `decided_at`, `created_restaurant` |
| `discovery_listing`, `discovery_listeddish` **(exist)** | The marketplace's public copy of listed branches and their dishes. See decision D26. |
| `reports_platformday` **(exists)** | `day`, and how many restaurants, orders, guests, reservations and reviews there were on the whole platform. Names no restaurant. |
| `plan` **(exists)** | `name`, `max_branches`, `max_members` (empty for no limit), `features`, `is_default`. A restaurant without a plan has no limits. |
| `two_factor`, `recovery_code` **(exist)** | The encrypted secret, `confirmed_at`, and `last_step`, so that no code works twice; one hash per recovery code |
| `audit_log` **(exists)** | `action`, `source` (api, command), `actor_id`, `target_type`, `target_id`, `restaurant_id` (optional), `ip` (platform events only), `details`, `created_at` (set by PostgreSQL). See below. |

#### The audit log

- **Add-only.** A trigger refuses every `UPDATE`, `DELETE` and `TRUNCATE`, even from the table's owner. The one exception is the role `rms_archiver`, for records older than 24 months. In production the app's role only has `SELECT` and `INSERT`.
- **Two kinds of event.** An empty `restaurant_id` means a platform event, visible only outside a tenant context. Otherwise it is that restaurant's own event, visible only in its context. A platform event about a restaurant names it as the target.
- **Retention** is at least two years. See [AUDIT_RETENTION.md](AUDIT_RETENTION.md).
- **No foreign keys**, so deleting another row cannot change or remove a record.
- It has a `restaurant_id` but is not a tenant table, so it has its own policies and its own tests, in `tests/test_audit_log.py`.

### Tenancy and access

| Table | Main columns and rules |
|---|---|
| `restaurant` **(exists)** | `name`, `slug` (unique), `status` (active, suspended), `currency` (default NPR), `city`, `cuisines`, `cover_image`, `logo`, `is_listed`, `plan_id` |
| `branch` **(exists)** | `name` (unique per restaurant), `address`, `phone`, `timezone` (default Asia/Kathmandu), `opening_hours` (JSON), `day_starts_at`, `accepts_pickup`, `latitude`, `longitude`, `is_active` |
| `restaurant_profile` **(exists)** | `description`, `phone`, `email` for guests. One per restaurant. |
| `membership` **(exists)** | `user_id` (empty while invited), `invited_email` (only while invited), `is_owner`, `status` (invited, active, suspended, removed), `suspended_by_owner`. One per person and restaurant, not counting removed ones. |
| `role` **(exists)** | `name`, `tier` (manager, employee); unique name per restaurant, ignoring case |
| `role_permission` **(exists)** | `role_id`, `permission`, `can_delegate` |
| `branch_assignment` **(exists)** | `membership_id`, `role_id`, `branch_id` (empty means all branches) |
| `permission_override` **(exists)** | `membership_id`, `permission`, `effect` (allow, deny), `branch_id` (empty means all branches where they work), `set_by_owner` |
| `ownership_change` **(exists)** | `kind` (first, add, transfer, remove, recovery), `status` (unconfirmed, waiting, completed, cancelled), `email` (cleared at the end), `requested_by`, `target`, `replaces_owners`, `not_before`, `expires_at` |
| `data_export` **(exists)** | `requested_by`, `status` (requested, ready, failed, expired), `file_name`, `file_key`, `sha256`, `size`, `expires_at`. The key exists only while the file does. |
| `access_grant` **(exists)** | `ticket_id`, `staff_id`, `areas`, `hours` (1 to 72), `reason`, `status` (requested, active, refused, ended), `approved_by`, `issued_by_platform`, `expires_at`. The database refuses an active one without an end and someone who allowed it. |

A restaurant must keep at least one active owner. `ownership.py` locks the restaurant row and checks this. A restaurant that was just approved has none until the applicant accepts.

### Menu and tables

| Table | Main columns and rules |
|---|---|
| `menu_category` **(exists)** | `name`, `position`, `is_archived` |
| `menu_item` **(exists)** | `category_id`, `name`, `description`, `price`, `image`, `is_archived` |
| `option_group` **(exists)** | `item_id`, `name`, `min_choices`, `max_choices` |
| `option` **(exists)** | `group_id`, `name`, `price_change` |
| `branch_menu_item` (B) **(exists)** | `item_id`, `price_override`, `is_available` |
| `floor` (B) **(exists)** | `name`, `position` |
| `floor_layout` (B) **(exists)** | `floor_id`, `name` (unique per floor), `width`, `depth` in cm, `objects_on_it` (JSON: tables by ID, walls, doors and so on, with place, size and rotation), `is_active` (one per floor), `version` |
| `dining_table` (B) **(exists)** | `floor_id`, `label` (unique per branch), `seats`, `cleaning_status` (clean, needed, cleaning), `is_archived`. Where it stands is in the floor's layouts. |
| `table_qr` (B) **(exists)** | `table_id`, `token` (unique), `revoked_at`. One active code per table. See decision D23. |

Tables are real rows because orders refer to them. Walls and decoration are JSON because nothing else does.

### Orders

| Table | Main columns and rules |
|---|---|
| `customer` **(exists)** | `user_id`. One per person and restaurant, so restaurants never share customer records. Has an extra policy like `membership`, so people can find their own rows. |
| `table_session` (B) **(exists)** | `kind` (dine_in, pickup), `table_id` (empty for pickup), `waiter_id`, `contact_name` and `contact_phone` (pickup), `opened_at`, `closed_at`. At most one open session per table, by partial unique index. |
| `session_participant` (B) **(exists)** | `session_id`, `customer_id` (optional), `display_name`, `token_hash` |
| `cart_item` (B) **(exists)** | `session_id`, `participant_id`, `item_id`, `options`, `quantity`, `note` |
| `order` (B) **(exists)** | `session_id`, `business_day`, `number` (unique per branch and day), `status`, `priority`, `version`, who placed it, `placed_at`, `started_at`, `ready_at`, `served_at` |
| `order_item` (B) **(exists)** | `order_id`, `item_id`, copied name and unit price, `quantity`, `note`, `status` |
| `order_item_option` (B) **(exists)** | `order_item_id`, copied name and price change |
| `order_event` (B) **(exists)** | `order_id`, `type`, `actor_id`, `data`. Add-only. |
| `order_counter` (B) **(exists)** | `business_day`, `last_number`. Gives short daily order numbers. |
| `waiter_call` (B) **(exists)** | `session_id`, `reason` (waiter, bill, cleaning), `handled_at`, `handled_by` |

An item is `waiting`, `preparing`, `ready`, `served` or `cancelled`, and the order's status follows from its items.

Order status: `placed → accepted → preparing → ready → served → completed`. `cancelled` is possible before `preparing`; after that it needs a permission and a reason.

### Billing and payments

| Table | Main columns and rules |
|---|---|
| `billing_settings` **(exists)** | Tax name and rate, whether prices include it, service charge, name and number for receipts, `demo_payments`. One per restaurant. |
| `bill` (B) **(exists)** | `session_id`, `number` (unique per branch, without gaps), `business_day`, `status` (open, paid, void), copied rates, stored sums, `receipt_token` |
| `bill_line` (B) **(exists)** | `bill_id`, `order_item_id`, `quantity`, `amount`. Lines for an item may not exceed the item itself. |
| `bill_reduction` (B) **(exists)** | A discount or coupon on a bill, copied. Also loyalty points: `points`, `points_of` |
| `discount`, `coupon` **(exist)** | Name, kind (percent, amount), value; coupons also have a code, minimum, dates and usage limit |
| `payment` (B) **(exists)** | `bill_id`, `method` (cash, card, online), `provider`, `is_simulated`, `amount`, `tendered`, `status`, `provider_reference` (unique per provider), `verified_at` |
| `payment_event` (B) **(exists)** | `payment_id`, `type`, `data`. Add-only. |
| `refund` (B) **(exists)** | `payment_id`, `amount`, `reason`, `approved_by`. Add-only. |
| `billing_simulatedcharge` **(exists)** | The pretend payment company's own records. Not a tenant table. |
| `idempotency_key` **(exists)** | `key`, `caller`, `request_hash`, `status`, `response`; unique per caller. Deleted after a day. |

Payment status: `created → pending → verified`, or `failed`, `expired`, `cancelled`. A late success found by a later check may move `expired` to `verified`; nothing moves `verified` back. Money returned is recorded as a refund.

### Stock, staff and finance

| Table | Main columns and rules |
|---|---|
| `ingredient` **(exists)** | `name`, `unit` (g, kg, ml, l, piece) |
| `recipe_line` **(exists)** | `item_id` or `option_id`, `ingredient_id`, `quantity` for one portion |
| `stock_level` (B) **(exists)** | `ingredient_id`, `quantity`, `low_stock_at`. A running total, updated with the movement. |
| `stock_movement` (B) **(exists)** | `ingredient_id`, `change`, `balance`, `reason` (purchase, sale, waste, count), source, `actor_id`. Add-only. |
| `supplier` **(exists)** | `name`, contact details |
| `purchase`, `purchase_line` (B) **(exist)** | Supplier, `status` (ordered, received, cancelled), total; ingredient, quantity, unit cost |
| `shift` (B) **(exists)** | `member_id`, `starts_at`, `ends_at`, `clocked_in_at`, `clocked_out_at` |
| `task` (B) **(exists)** | `title`, `assigned_to` (empty for anyone), `due_at`, `done_at`, `done_by` |
| `expense` (B) **(exists)** | `category`, `amount`, `spent_on`, `from_till`, `note` |
| `shift_report` (B) **(exists)** | `business_day` (unique per branch), opening, expected and counted cash, `figures` as they were, `submitted_by` |
| `salary`, `salary_payment` **(exist)** | Amount, period and start date; amount paid, for which days, when. Payments are add-only. |
| `notification` **(exists)** | `membership_id`, `type`, `data`, `read_at`. Deleted after 60 days. |

### Customers and communication

| Table | Main columns and rules |
|---|---|
| `reservation` (B) **(exists)** | `customer_id` (empty when staff wrote it down), `table_id` (optional), `name`, `phone`, `party_size`, `starts_at`, `ends_at`, `status` (requested, confirmed, declined, cancelled, seated, no_show), `note`, `answer`, `handled_by` |
| `review` (B) **(exists)** | `session_id`, `customer_id`; one per person and visit. `rating` (1 to 5), `comment`, `is_hidden`, `reply` |
| `complaint` (B) **(exists)** | `customer_id` or `name`, `session_id` (optional), `body`, `status` (open, in_progress, resolved), `assigned_to`, `resolution` |
| `loyalty_program` **(exists)** | `is_active`, `points_per_100`, `point_value`, `minimum_points`. One per restaurant. |
| `loyalty_entry` **(exists)** | `customer_id`, `points`, `reason` (earned, spent, returned, refunded, adjusted), `bill_id`. Add-only. The balance is the sum. |
| `conversation` (B) **(exists)** | `customer_id` (optional), `token_hash`, `handler` (bot, waiting, person), `assigned_to`, `last_message_at`, `closed_at` |
| `conversation_message` (B) **(exists)** | `conversation_id`, `sender` (customer, bot, staff), `member_id`, `body`. Add-only. |
| `chat_settings` **(exists)** | `is_enabled`, `welcome`, `closing_message`. One per restaurant. |
| `chatbot_rule` **(exists)** | `keywords`, `answer_type`, `answer`, `position` |
| `team_message` **(exists)** | `branch_id` (empty for the whole team), `member_id`, `body`. Add-only. Its own table, so staff messages cannot appear in a customer conversation. |
| `support_ticket` **(exists)** | `subject`, `status` (open, answered, closed), `opened_by`. Platform staff can list it through one extra read-only policy. |
| `support_message` **(exists)** | `ticket_id`, `author_id`, `from_platform`, `body`. Add-only. |
| `site` **(exists)** | `brand_color`, `accent_color`, `font`, `sections` (JSON: kind, texts, IDs of pictures and dishes, order), `version`. One per restaurant. |
| `site_image` **(exists)** | `path`. Deleted after a day when no section uses it. |

## 5. Indexing

- Tenant indexes begin with `restaurant_id` (or `branch_id` for branch tables), matching how every query filters.
- Live screens get partial indexes, such as orders that are not completed or cancelled.
- Other indexes wait for measured need.

## 6. Reporting

Reports are plain queries on the live tables. If they become slow, daily summary tables can be added without changing anything else.
