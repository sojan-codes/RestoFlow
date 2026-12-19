# Installation guide

How to run your own copy on one Linux server, either as a platform for many restaurants or for a single one. Everything used here is free software. You pay only for the server and the domain name.

**State on 2026-12-19:** the database roles, the migration, archiving, backup and restore are rehearsed automatically by `scripts/rehearse.py`. The browser tests with `--production` use the site with the production settings, those roles, Redis, the scheduler, and Caddy with `deploy/Caddyfile` over HTTPS. The containers themselves were **not yet started anywhere**, because the development machine has no Docker. So `deploy/compose.yaml` and the build in `deploy/Dockerfile` may need small corrections. Do the first installation on a test server.

## 1. What you need

- A Linux server with 2 CPU cores, 4 GB of memory and 40 GB of disk, with [Docker Engine](https://docs.docker.com/engine/install/) and its Compose plugin.
- A domain name that points to the server. Ports 80 and 443 must be open. Keep every other port closed except SSH.
- An email account that can send by SMTP. Without it nobody can register or reset a password.
- Python 3 on the server, for two small scripts. Most Linux systems have it.

## 2. Set it up

```sh
git clone <address of the repository> rms && cd rms
python3 scripts/make_env.py restaurants.example.com        # add --single for one restaurant
nano deploy/.env                                           # fill in the three email lines
docker compose -f deploy/compose.yaml up -d --build
docker compose -f deploy/compose.yaml ps                   # wait until web is "healthy"
```

`make_env.py` writes `deploy/.env` with new random passwords. Keep a copy of that file somewhere safe, away from the server. Without its `DJANGO_SECRET_KEY`, two-factor codes stop working and everyone is signed out.

Create the first person in charge. It asks for a name and a password:

```sh
docker compose -f deploy/compose.yaml exec web python manage.py create_platform_owner --email you@example.com
```

**For a single restaurant**, also create it. The owner can be the same person:

```sh
docker compose -f deploy/compose.yaml exec web python manage.py setup_restaurant --name "Himal Kitchen" --owner you@example.com
```

Open `https://restaurants.example.com/login` and sign in. You are asked to set up two-factor sign-in first. Keep the recovery codes.

### First steps inside

1. *Settings*: address, opening hours, and whether to show the restaurant in the public list.
2. *Menu and prices*, then *Tables and QR codes*. Print the codes.
3. *Settings*, tax and service charge. They start at zero. **Ask an accountant what your bills must show.** The software does not check it.
4. *Staff*: invite people and give them roles.

## 3. Check that it works

| What | How |
|---|---|
| The parts around the app | *Platform, Settings* shows "All well". Right after the installation it may say that the cleanup did not run yet. |
| Email | Register with another address. The link must arrive. |
| Live updates | Open the kitchen screen on one device and order on another. It must show up by itself. |
| Security headers | [securityheaders.com](https://securityheaders.com) with your address |

## 4. Backups

A backup holds every restaurant's data, so it needs the role `rms_backup`. Run this daily from the server's cron. `rms_db_port` stands for a port of the database that only the server itself can reach. The simplest way is a file `deploy/compose.override.yaml`:

```yaml
services:
  db: { ports: ["127.0.0.1:5432:5432"] }
```

Then, with `postgresql-client-18` installed on the server:

```sh
. deploy/.env
python3 scripts/backup.py make --to /var/backups/rms --keep 14 \
  --database "postgres://rms_backup:$BACKUP_DB_PASSWORD@127.0.0.1:5432/rms" \
  --files "$(docker volume inspect -f '{{.Mountpoint}}' rms_public)"
```

**Copy each backup to another place**, because a backup on the same server is lost together with it. Backups contain names, email addresses and phone numbers and are not encrypted, so encrypt what leaves the server, for example:

```sh
tar -C /var/backups/rms -c rms-2026-12-19T030000 | openssl enc -aes-256-cbc -pbkdf2 -salt -pass file:/root/backup.pass > copy.tar.enc
```

Also keep `deploy/.env` with them, but not in the same place.

### Restoring

Practise this before you need it. Restore into a new, empty installation that has the same `deploy/.env`:

```sh
docker compose -f deploy/compose.yaml up -d db        # makes the roles and an empty database
python3 scripts/backup.py restore --from /var/backups/rms/rms-2026-12-19T030000 \
  --database "postgres://rms_owner:$OWNER_DB_PASSWORD@127.0.0.1:5432/rms" --files /tmp/rms-files
docker compose -f deploy/compose.yaml up -d
docker cp /tmp/rms-files/. rms-web-1:/files/public/
```

The script checks the backup first, and refuses to write over existing data.

## 5. Updating

```sh
python3 scripts/backup.py make ...                      # as above
git pull
docker compose -f deploy/compose.yaml up -d --build     # migrates by itself before starting
```

To go back, restore the backup with the earlier version of the code. Migrations can be undone, but data that came in meanwhile may not fit.

## 6. When something is wrong

- `docker compose -f deploy/compose.yaml logs web` and `... logs worker`. Each line is JSON. They hold no passwords, cookies or tokens.
- `docker compose -f deploy/compose.yaml exec web python manage.py check_system` says what is missing. The scheduler runs it every 15 minutes and sends problems to `ALERT_EMAIL`. If the whole server is down it cannot, so let a free service such as [Uptime Kuma](https://github.com/louislam/uptime-kuma) on another machine watch `https://.../api/v1/health/`.
- Someone lost their phone *and* their recovery codes: verify who they are, then run `... exec web python manage.py reset_two_factor --email them@example.com`.

## 7. Every month, once the first records are two years old

Archive old audit records. See [AUDIT_RETENTION.md](AUDIT_RETENTION.md), section 3.

## 8. Before real guests use it

Go through [SECURITY.md](SECURITY.md), section 6. Some of it only you can do: taxes, data protection, and a review by someone from outside.
