# Production requirements

This lists what the current code needs in production. The full installation guide comes in Phase 9. Nothing has been deployed yet.

## 1. Processes

| Process | Command | Notes |
|---|---|---|
| Web server | `daphne config.asgi:application` | Runs behind a reverse proxy that handles HTTPS |
| Job worker | `python manage.py db_worker` | Without it, no email is sent and no export is made or deleted. Restart it after each deployment. |
| Daily cleanup | `python manage.py housekeeping` | From cron or another scheduler. Deletes expired sessions, old attempt counters, finished jobs, applications that were never confirmed, and forgotten export files. |
| Payment check | `python manage.py check_payments` | Every five minutes. Finds payments whose background job was lost. Needed once a payment provider is connected. |

PostgreSQL 15 or newer and Redis are also required.

## 2. Database roles

Use two roles. The app must never connect as the one that owns the tables.

| | `rms_owner` | `rms_app` |
|---|---|---|
| Used for | `manage.py migrate` only | Web server, worker and housekeeping |
| Owns the tables | Yes | No |
| May | Create and change tables | Read, add, change and delete rows |
| Row-level security | Applies | Applies, and cannot be switched off |

Neither may be a superuser or have `BYPASSRLS`, because PostgreSQL ignores row-level security for such roles. The app checks this on every new connection and refuses to run.

Run this once, as a PostgreSQL administrator. Connect to the new database before the second block.

```sql
CREATE ROLE rms_owner LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
CREATE ROLE rms_app LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
CREATE DATABASE rms OWNER rms_owner;
```

```sql
REVOKE ALL ON DATABASE rms FROM PUBLIC;
GRANT CONNECT ON DATABASE rms TO rms_app;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO rms_app;
ALTER DEFAULT PRIVILEGES FOR ROLE rms_owner IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO rms_app;
ALTER DEFAULT PRIVILEGES FOR ROLE rms_owner IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO rms_app;
```

Set the passwords with `\password rms_owner` and `\password rms_app` in `psql`, so they do not end up in a command history.

The last two statements cover tables created later, so run them before the first migration. Then migrate as the owner, and run everything else as `rms_app`:

```
DATABASE_URL=postgres://rms_owner:...@host/rms python manage.py migrate
```

Keep the owner's password out of the web server's environment.

The audit log's migration takes the right to change or delete its records away from every role except the owner. So never run `GRANT ALL ON ALL TABLES` for `rms_app` afterwards. To check, this must return only `INSERT` and `SELECT`:

```
SELECT privilege_type FROM information_schema.role_table_grants
WHERE table_name = 'audit_auditlog' AND grantee = 'rms_app';
```

After the first migration, create the Platform Owner on the server, using the `rms_app` role:

```
python manage.py create_platform_owner --email you@example.com
```

Development uses one role for both jobs, because the test suite creates and drops databases.

## 3. Settings

Set `DJANGO_SETTINGS_MODULE=config.settings.prod`. The app refuses to start if any of these is missing:

| Variable | Meaning |
|---|---|
| `DJANGO_SECRET_KEY` | Long and random. Changing it signs everyone out and cancels links already sent by email. |
| `DATABASE_URL` | The `rms_app` role |
| `REDIS_URL` | Redis server |
| `DJANGO_ALLOWED_HOSTS` | The site's host names |
| `FRONTEND_URL` | Where links in emails point. Must start with `https://`. |
| `DEFAULT_FROM_EMAIL` | Sender address |
| `EMAIL_URL` | Any SMTP server, for example `smtp+tls://user:password@smtp.example.com:587` |
| `PRIVATE_FILES_ROOT` | Folder for data exports. The web server and the job worker must both reach it, and nothing else should. Never put it where the web server publishes files. |
| `PUBLIC_FILES_ROOT` | Folder for pictures uploaded by restaurants. The web server must publish it at `/media/`, only as files and never as programs. |
| `DJANGO_TRUSTED_PROXY_COUNT` | How many proxies of yours are in front of the app, usually `1` |

Leave `ALLOW_SIMULATED_PAYMENTS` unset, except on an installation that is only for demonstrations.

Optional: `DJANGO_SESSION_SECONDS` (default 12 hours), `DJANGO_HSTS_SECONDS`, `DJANGO_CSRF_TRUSTED_ORIGINS`.

## 4. Reverse proxy

- Serve the frontend and the API from the same host name.
- Set `X-Forwarded-Proto` itself, replacing anything the visitor sent.
- Add the visitor's address to the end of `X-Forwarded-For`. Sign-in limits rely on it. If `DJANGO_TRUSTED_PROXY_COUNT` is too low, all visitors share one limit; if it is too high, visitors can fake their address.
- Do not let visitors reach the app server directly.

## 5. Audit log storage

The log only grows. Nothing deletes old records, and the app cannot. Back it up with the rest of the database, and watch its size. The retention period and the design for archiving old records are in [AUDIT_RETENTION.md](AUDIT_RETENTION.md).
