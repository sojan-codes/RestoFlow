-- The database and its roles. Run once, as a PostgreSQL administrator, with psql:
--   psql -v owner_password=... -v app_password=... -v archiver_password=... \
--        -v backup_password=... -v database=rms -f roles.sql
-- Reasons: docs/DEPLOYMENT.md, section 2. scripts/rehearse.py tries all of this out.

\set ON_ERROR_STOP on

-- Owns the tables. Used only for "manage.py migrate".
CREATE ROLE rms_owner LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD :'owner_password';
-- The app, the worker and the scheduler. Can change rows, but no table and no protection.
CREATE ROLE rms_app LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD :'app_password';
-- Moves old audit records into files. See docs/AUDIT_RETENTION.md.
CREATE ROLE rms_archiver LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD :'archiver_password';
-- Backups. Only this role sees past row-level security, because a backup must hold every
-- restaurant. It can read and nothing else. The app refuses to run with such a role.
CREATE ROLE rms_backup LOGIN NOSUPERUSER BYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD :'backup_password';
ALTER ROLE rms_backup SET default_transaction_read_only = on;

CREATE DATABASE :"database" OWNER rms_owner;
\connect :"database"

REVOKE ALL ON DATABASE :"database" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"database" TO rms_app, rms_archiver, rms_backup;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO rms_owner;
GRANT USAGE ON SCHEMA public TO rms_app, rms_archiver, rms_backup;

-- For the tables that migrations will create.
ALTER DEFAULT PRIVILEGES FOR ROLE rms_owner IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO rms_app;
ALTER DEFAULT PRIVILEGES FOR ROLE rms_owner IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO rms_app;
ALTER DEFAULT PRIVILEGES FOR ROLE rms_owner IN SCHEMA public
  GRANT SELECT ON TABLES TO rms_backup;
ALTER DEFAULT PRIVILEGES FOR ROLE rms_owner IN SCHEMA public
  GRANT SELECT ON SEQUENCES TO rms_backup;
