# Roadmap

Each phase ends with working, tested software and waits for approval before the next. The order follows dependencies: nothing tenant-related is built before isolation is proven.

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
6. **Screens** for all of the above.

*Done when:* a restaurant can apply, be approved, sign in, and add a manager and a waiter, and the tests in [PERMISSIONS.md](PERMISSIONS.md) section 9 pass.

## Phase 2: Restaurant setup and public menu

Branches, menu with images and options, availability per branch, tables with QR codes, public restaurant page.

*Done when:* a guest can scan a code and browse the correct branch's menu on a phone.

## Phase 3: Ordering and kitchen

Table sessions, carts, group ordering, order changes before preparation, live order board, Kitchen Display System, waiter assignment and calls, table transfer, cleaning status. Redis is introduced here.

*Done when:* an order goes from a guest's phone to the kitchen and back to "served", live, and screens recover after losing their connection.

## Phase 4: Billing and payments

Bills, splitting, cash and card recording, discounts and coupons, receipts, refunds, eSewa and Khalti in test mode, re-checking of pending payments.

*Needs first:* tax and invoice rules, and provider test accounts.

*Done when:* repeated, forged, late and wrong-amount callbacks are all tested and handled.

## Phase 5: Stock, staff and expenses

Ingredients, recipes, stock movements, low-stock alerts, suppliers, purchases, shifts, tasks, shift reports, salaries, expenses.

*Done when:* a served order reduces stock, and a day can be closed with a shift report.

## Phase 6: Customers and communication

Reservations, reviews, complaints, loyalty, rule-based chatbot, live chat with manager takeover, team chat, support tickets and support access grants.

*Done when:* a customer can move from chatbot to a person, and staff can close the conversation with its history kept.

## Phase 7: Floor plans and website builder

2D floor editor, 3D preview, live occupancy on the plan, branding, website sections.

*Done when:* one saved layout appears correctly in the editor, the live view and 3D.

## Phase 8: Reports

Revenue, expenses, profit, branch and period comparison, employee performance, platform analytics.

*Done when:* report totals match bills and payments in tests.

## Phase 9: Launch readiness and independent deployment

Two-factor sign-in, Content Security Policy, archiving of old audit records, containers, backup and restore, monitoring, load testing, single-restaurant setup, plan limits, installation guide, external security review.

*Done when:* someone new can install it from the guide, and the checklist in [SECURITY.md](SECURITY.md) section 6 is complete.

If real restaurants should try the platform earlier, the security items in Phase 9 move ahead of that trial.

## The next task

**Phase 1, step 6: screens for Phase 1.**

Everything built so far works only through the API, apart from the application form. This step makes it usable:

- sign-in, registration, password reset, and confirming the password;
- the pages that email links open: joining a team, and confirming or accepting ownership;
- for owners and managers: dashboard, staff, roles, owners, audit log and data export;
- for the platform: applications, restaurants, staff, audit log, settings and recovery;
- a shared design with navigation that shows only what the person may use.

The API keeps making every decision. Screens only hide what would be refused anyway.

After this step, Phase 1 is complete: a restaurant can apply, be approved, sign in, and add a manager and a waiter.
