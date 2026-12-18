# Progress

Last updated: 2026-12-18

**Current phase:** Phase 0 (planning and foundation). Waiting for approval to start Phase 1.

## Done

- Inspected the machine and recorded versions (below).
- Wrote the planning documents in `docs/`.
- Backend foundation: Django on ASGI, split settings, deny-by-default API, email-based user model with Argon2 password hashing, health endpoint, health WebSocket, OpenAPI schema.
- Frontend foundation: React, TypeScript, Vite, Tailwind, routing, typed API client generated from the backend schema, status page.
- Project-only PostgreSQL cluster, managed by `scripts/dev-db.ps1`.
- Tested the tenant-isolation design in a throwaway database (results in `docs/SECURITY.md`).

## Not built yet

Everything a restaurant or customer would use. There is no login screen, login API, restaurant, branch, role, menu, order or payment code. The status page only proves the parts are connected.

## Next task (needs approval)

Phase 1, step 1: the tenant isolation core. See `docs/ROADMAP.md`.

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

## Environment notes

- Windows 11, Python 3.14.6, Node 24.18.0, PostgreSQL 18.4. Docker is not installed.
- The installed PostgreSQL service on port 5432 is not used or changed. The project runs its own cluster on port 5433.
- Port 8000 was already taken by another program, so the backend uses 8010.
- Redis is only present inside WSL. Development does not need it; production does. The Redis configuration has not been run yet.
- The folder is not a Git repository yet.

## Questions for the project owner

1. Which open-source licence should the project use? Needed before the code is published.
2. Is Nepal the launch market, with NPR and the Asia/Kathmandu timezone as defaults? The documents assume so.
3. Which tax and invoice rules must bills follow (VAT, service charge, numbering)? Needed before Phase 4, ideally from an accountant.
4. When a restaurant is suspended, should its staff keep read-only access to past records? The documents assume no access except for the owner's data export.
