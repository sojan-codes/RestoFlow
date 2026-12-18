# Progress

Last updated: 2026-12-18

**Current phase:** Phase 1, step 1 (tenant isolation core) is complete. Waiting for approval to start step 2.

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

## Not built yet

Everything a restaurant or customer would use. There is no way to sign in, no platform staff, roles or permissions, no data export, and no menu, order or payment code. The only page is the status page.

Known security limits are listed in `docs/SECURITY.md`, section 1.

## Next task (needs approval)

Phase 1, step 2: sign-in. See `docs/ROADMAP.md`.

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
- D10: Background jobs run from a PostgreSQL-backed queue.

Made by the project owner on 2026-12-18:

- MIT licence.
- Launch market Nepal, with NPR and Asia/Kathmandu as defaults.
- Tax and invoice rules are settled before billing is built (Phase 4). The billing design stays flexible until then.
- Suspension blocks normal access for everyone at the restaurant. Records are kept, and authorized owners can export them. The access rule for this is built and tested; the export itself comes in step 5, with the audit log.

Made while building step 1:

- Membership and branch assignment moved forward from step 4, because employee and branch access could not be tested without them. Step 4 adds roles to the same table.
- The tenant context opens before the membership check, so that check is itself covered by row-level security.

## Environment notes

- Windows 11, Python 3.14.6, Node 24.18.0, PostgreSQL 18.4. Docker is not installed.
- The installed PostgreSQL service on port 5432 is not used or changed. The project runs its own cluster on port 5433.
- Port 8000 was already taken by another program, so the backend uses 8010.
- Redis is only present inside WSL. Development does not need it; production does. The Redis configuration has not been run yet.

## Open question

Which tax and invoice rules must bills follow (VAT, service charge, numbering)? Needed before Phase 4, ideally from an accountant.
