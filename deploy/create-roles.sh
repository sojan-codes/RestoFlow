#!/bin/sh
# The PostgreSQL image runs this once, when its volume is still empty. It may read this file into
# its own start script instead of running it, so nothing here changes the shell's settings.
psql --username postgres --dbname postgres \
  -v owner_password="${OWNER_DB_PASSWORD:?}" \
  -v app_password="${APP_DB_PASSWORD:?}" \
  -v archiver_password="${ARCHIVER_DB_PASSWORD:?}" \
  -v backup_password="${BACKUP_DB_PASSWORD:?}" \
  -v database=rms -f /roles.sql || exit 1
