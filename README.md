# Restaurant Management Platform

A marketplace where people find restaurants and order food, and a multi-tenant, web-based platform for running those restaurants. Many restaurants share one installation with their data kept apart, and anyone will be able to run their own copy.

All planned phases are built, and nothing has been deployed yet. It has sign-in, platform staff, restaurant applications, branches, staff roles and permissions, ownership, data export, an audit log, menus, tables with QR codes and public pages, with each restaurant's data kept apart. Guests order from their table or for pickup, and the kitchen and waiters follow along live. Bills can be split, paid in cash or by card, and paid online with a clearly labelled simulated provider. Stock, purchases, shifts, tasks, expenses, pay and daily closing are covered too. Guests can reserve, review, collect points and chat, first with a rule-based chatbot and then with a person. Owners draw floor plans and see them live and in 3D, put together their own page, and read reports. See [PROGRESS.md](PROGRESS.md), also for what is not done.

## Documents

- [Requirements](docs/SRS.md)
- [Architecture and decisions](docs/ARCHITECTURE.md)
- [Database design](docs/DATABASE.md)
- [API structure](docs/API.md)
- [Permissions](docs/PERMISSIONS.md)
- [Security risks](docs/SECURITY.md)
- [Roadmap](docs/ROADMAP.md)
- [Installation guide](docs/INSTALL.md)
- [Production requirements](docs/DEPLOYMENT.md)
- [Audit log retention](docs/AUDIT_RETENTION.md)
- [Restaurant ownership](docs/OWNERSHIP.md)

## Requirements

- Python 3.14
- Node.js 22.12 or newer
- PostgreSQL 15 or newer (developed on 18)

## First-time setup (Windows)

Run from the project folder in PowerShell:

```powershell
# 1. Database: creates a project-only cluster on port 5433 and writes backend/.env.
#    If that port is taken, add -Port with another one.
powershell -ExecutionPolicy Bypass -File scripts/dev-db.ps1 init

# 2. Backend
py -3.14 -m venv backend/.venv
backend/.venv/Scripts/python -m pip install --upgrade pip
backend/.venv/Scripts/python -m pip install -r backend/requirements/dev.txt
backend/.venv/Scripts/python backend/manage.py migrate

# 3. Frontend
npm --prefix frontend install
```

To create the first Platform Owner, run this and answer the questions:

```powershell
backend/.venv/Scripts/python backend/manage.py create_platform_owner --email you@example.com
```

For sample restaurants, five weeks of orders and a sign-in for every kind of person, run this in development. It writes the sign-ins to `.local/demo-logins.txt`:

```powershell
backend/.venv/Scripts/python backend/manage.py seed_demo
```

On other systems, or to use your own PostgreSQL server, copy `backend/.env.example` to `backend/.env` and fill it in instead of step 1.

## Running it

After a restart, start the database first:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/dev-db.ps1 start
```

Then use three terminals:

```powershell
backend/.venv/Scripts/python backend/manage.py runserver 8010
```

```powershell
backend/.venv/Scripts/python backend/manage.py db_worker
```

```powershell
npm --prefix frontend run dev
```

The second one runs background jobs. In development, emails are not sent: they appear in that terminal, including registration and password reset links. To really send them, set `EMAIL_URL` and `DEFAULT_FROM_EMAIL` in `backend/.env`, as [.env.example](backend/.env.example) shows, and restart that program. For Gmail, `backend/.venv/Scripts/python scripts/set_gmail.py` asks for the App Password and writes both.

To scan QR codes with a phone in the same Wi-Fi, set `FRONTEND_URL` in `backend/.env` to this computer's address there, for example `http://192.168.1.20:5173`, and restart all three. Only use that in a network you trust. Codes that were printed or shown before keep the old address.

Open http://localhost:5173. On http://localhost:5173/status, both rows should say "Working".

## Checks

All of them at once, from the project folder: `backend/.venv/Scripts/python .blocks/checks.py`. Or one by one.

Backend, from `backend/`:

```powershell
.venv/Scripts/python -m pytest
.venv/Scripts/ruff check .
.venv/Scripts/ruff format --check .
.venv/Scripts/python manage.py makemigrations --check --dry-run
```

In a real browser, also from `backend/`. It needs the database and an installed Chrome, and makes a site of its own that it deletes again:

```powershell
.venv/Scripts/python -m pytest -c browser_tests/pytest.ini browser_tests
```

With `--production` at the end, the site is put together as on a server: production settings, the real database roles, Redis, HTTPS and the proxy from `deploy/`. That needs [Caddy](https://caddyserver.com/download), in `.local/tools/caddy`, on the PATH or named in `RMS_CADDY`, and Redis, on the PATH or inside WSL.

Frontend, from `frontend/`:

```powershell
npm run lint
npm run test
npm run build
```

After changing an API endpoint, regenerate the schema and the frontend types:

```powershell
# from backend/
.venv/Scripts/python manage.py spectacular --file openapi.yaml --validate --fail-on-warn
# from frontend/
npm run gen:api
```

## Layout

```
backend/config/      settings, URLs, ASGI entry point
backend/apps/        one Django app per area (core, accounts, audit, tenancy, access,
                     platform_admin, applications, exports, menu, tables, orders,
                     discovery, billing, inventory, workforce, notifications, engagement, messaging, support, website, reports)
backend/tests/       tests, including the tenant isolation attacks
backend/browser_tests/  whole journeys in Chrome, from the QR code to the receipt
frontend/src/api/    API client and generated types
frontend/src/pages/  one component per route: account, manage (restaurants), platform
frontend/src/lib/    session, permissions, and how changes are sent
frontend/src/components/  shared design
scripts/             database for development, backup, rehearsal of production, load test
deploy/              containers, proxy and database roles for a server
.blocks/             small tools: run all checks, photograph and check pages
docs/                planning documents
```

## Licence

[MIT](LICENSE)
