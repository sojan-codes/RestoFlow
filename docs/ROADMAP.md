# Roadmap

Each phase ends with working, tested software. The order follows dependencies: nothing tenant-related is built before isolation is proven.

Every phase must also:

- add cross-restaurant and permission tests for each new endpoint;
- use migrations for all database changes;
- update the API schema, `PROGRESS.md` and any changed decision.

## Phase 0: Planning and foundation (complete)

Planning documents, backend and frontend skeletons, development database.

## Phase 1: Accounts, tenancy and permissions

1. **Tenant isolation core (complete).** Restaurant, Branch, Membership and BranchAssignment tables, tenant context, row-level security, composite foreign keys, three read-only endpoints, and the tests that try to break them.
2. **Sign-in (complete).** Registration, login, logout, current user, password reset, attempt limits, error format, and the job queue for email.
3. **Platform staff and audit log (complete).** The three platform roles, the command that creates the first Platform Owner, the audit log, and the restaurant list with suspension, moved here from item 5.
4. **Restaurant roles and permissions (complete).** Custom roles, permissions per branch, the rules on who may give what, invitations, the restaurant's own audit log, and the retention setting.
5. **Applications, ownership and data export (complete).** Public form with status page, review, approval that creates the restaurant and invites its owner, several owners, transfer, removal, recovery, and protected data export.
6. **Screens (complete)** for all of the above.

*Done when:* a restaurant can apply, be approved, sign in, and add a manager and a waiter, and the tests in [PERMISSIONS.md](PERMISSIONS.md) section 9 pass.

## Phase 2: Restaurant setup and public menu (complete)

Branches, menu with images and options, availability per branch, tables with QR codes, public restaurant page.

*Done when:* a guest can scan a code and browse the correct branch's menu on a phone.

## Phase 3: Ordering, kitchen and marketplace (complete)

Table sessions, carts, group ordering, order changes before preparation, live order board, Kitchen Display System, waiter assignment and calls, table transfer, cleaning status, pickup orders, and the public marketplace. Redis is needed in production from here on.

*Done when:* an order goes from a guest's phone to the kitchen and back to "served", live, and screens recover after losing their connection.

## Phase 4: Billing and payments (complete, with simulated online payments)

Bills, splitting, cash and card recording, discounts and coupons, receipts, refunds, eSewa and Khalti in test mode, re-checking of pending payments.

*Still open:* the tax and invoice rules, which each restaurant sets itself for now, and a real payment provider, which needs a merchant account and the project owner's permission.

*Done when:* repeated, forged, late and wrong-amount callbacks are all tested and handled.

## Phase 5: Stock, staff and expenses (complete)

Ingredients, recipes, stock movements, low-stock alerts, suppliers, purchases, shifts, tasks, shift reports, salaries, expenses.

*Done when:* a cooked order reduces stock, and a day can be closed with a shift report.

## Phase 6: Customers and communication (complete)

Reservations, reviews, complaints, loyalty, rule-based chatbot, live chat with manager takeover, team chat, support tickets and support access grants.

*Done when:* a customer can move from chatbot to a person, and staff can close the conversation with its history kept.

## Phase 7: Floor plans and website builder (complete)

2D floor editor, 3D preview, live occupancy on the plan, branding, website sections.

*Done when:* one saved layout appears correctly in the editor, the live view and 3D.

## Phase 8: Reports (complete)

Revenue, expenses, profit, branch and period comparison, employee performance, platform analytics.

*Done when:* report totals match bills and payments in tests.

## Phase 9: Launch readiness and independent deployment (built, not yet deployed)

Two-factor sign-in, Content Security Policy, archiving of old audit records, containers, backup and restore, monitoring, load testing, single-restaurant setup, plan limits, installation guide, external security review.

Also a review of the design and usability of the whole frontend.

*Still open:* starting the containers on a real server, and the external security review. Neither can be done on the development machine. Everything inside the containers runs there together, in the browser tests with `--production`.

*Done when:* someone new can install it from the guide, and the checklist in [SECURITY.md](SECURITY.md) section 6 is complete.

If real restaurants should try the platform earlier, the security items in Phase 9 move ahead of that trial.
