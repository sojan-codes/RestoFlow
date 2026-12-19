# Production requirements

This lists what the code needs in production, and why. To install it, follow [INSTALL.md](INSTALL.md), which uses the files in `deploy/`. Nothing has been deployed yet.

## 1. Processes

| Process | Command | Notes |
|---|---|---|
| Web server | `daphne config.asgi:application` | Runs behind a reverse proxy that handles HTTPS |
| Job worker | `python manage.py db_worker` | Without it, no email is sent and no export is made or deleted. Restart it after each deployment. |
| Scheduler | `python manage.py run_schedule` | Runs the three commands below at their times. Use it, or a cron of your own. |
| Daily cleanup | `python manage.py housekeeping` | From cron or another scheduler. Deletes expired sessions, old attempt counters, finished jobs, applications that were never confirmed, and forgotten export files. |
| Payment check | `python manage.py check_payments` | Every five minutes. Finds payments whose background job was lost. Needed once a payment provider is connected. |
| System check | `python manage.py check_system --mail` | Every 15 minutes. Fails, and writes to `ALERT_EMAIL`, when the worker, Redis, the cleanup or the disk needs attention. |

PostgreSQL 15 or newer and Redis are also required.

## 2. Database roles

Use the roles below. The app must never connect as the one that owns the tables.

| | `rms_owner` | `rms_app` | `rms_archiver` | `rms_backup` |
|---|---|---|---|---|
| Used for | `manage.py migrate` only | Web server, worker, scheduler | `manage.py archive_audit` | `scripts/backup.py` |
| May | Create and change tables | Read, add, change and delete rows | Read and delete audit records older than 24 months | Read everything, change nothing |
| Row-level security | Applies | Applies, and cannot be switched off | Applies | Does not apply, because a backup must hold every restaurant |

None may be a superuser, and only `rms_backup` has `BYPASSRLS`. The app checks this on every new connection, and refuses to run with a role that PostgreSQL would let past row-level security.

`deploy/roles.sql` makes the roles and the database. Run it once, as a PostgreSQL administrator. The file says how. The statements that cover tables created later are in it, so run it before the first migration.

If `rms_archiver` is made only after the migrations, run this as the owner:

```sql
GRANT SELECT, INSERT, DELETE ON audit_auditlog TO rms_archiver;
GRANT SELECT ON platform_admin_platformsettings TO rms_archiver;
```

`scripts/rehearse.py` tries all of this out in a PostgreSQL cluster of its own: the roles, attacks on the audit log, an archive, a backup, and restoring it.

Migrate as the owner, and run everything else as `rms_app`:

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

Platform staff and restaurant owners must use two-factor sign-in (`REQUIRE_TWO_FACTOR`, on by default). Switch that off only for a demonstration.

After changing `DJANGO_SECRET_KEY`, keep the old one in `DJANGO_SECRET_KEY_FALLBACKS`. Otherwise two-factor codes stop working, because their secrets are encrypted with it.

`SINGLE_RESTAURANT=true` makes an installation the website of one restaurant: no marketplace and no applications. `ALERT_EMAIL` hears of problems.

Optional: `DJANGO_SESSION_SECONDS` (default 12 hours), `DJANGO_HSTS_SECONDS`, `DJANGO_CSRF_TRUSTED_ORIGINS`.

## 4. Reverse proxy

- Serve the frontend and the API from the same host name.
- Set `X-Forwarded-Proto` itself, replacing anything the visitor sent.
- Add the visitor's address to the end of `X-Forwarded-For`. Sign-in limits rely on it. If `DJANGO_TRUSTED_PROXY_COUNT` is too low, all visitors share one limit; if it is too high, visitors can fake their address.
- Do not let visitors reach the app server directly.
- Send the Content Security Policy and the other headers from `deploy/Caddyfile`. `npm run preview` in `frontend/` reads the policy from there, so every page can be tried with it.

## 5. Audit log storage

The app can only add to the log. Once a month, `archive_audit` moves records that are past the retention period into encrypted files. The period, the commands and the reasons are in [AUDIT_RETENTION.md](AUDIT_RETENTION.md).
