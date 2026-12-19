from django.db import migrations

# The role rms_archiver (docs/DEPLOYMENT.md) may read and delete records older than 24 months,
# and no others. The role does not have to exist: without it, nobody can delete anything. The
# retention setting can make the period longer, but nothing can make it shorter than this.
ALLOW = """
CREATE POLICY audit_archive_read ON audit_auditlog FOR SELECT
  USING (current_user = 'rms_archiver' AND created_at < now() - interval '24 months');
CREATE POLICY audit_archive_delete ON audit_auditlog FOR DELETE
  USING (current_user = 'rms_archiver' AND created_at < now() - interval '24 months');

CREATE OR REPLACE FUNCTION audit_refuse_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' AND current_user = 'rms_archiver' THEN
    IF TG_LEVEL = 'STATEMENT' THEN
      RETURN NULL;
    ELSIF OLD.created_at < now() - interval '24 months' THEN
      RETURN OLD;
    END IF;
  END IF;
  RAISE EXCEPTION 'The audit log can only be added to.' USING ERRCODE = 'insufficient_privilege';
END $$;
CREATE TRIGGER append_only_rows BEFORE DELETE ON audit_auditlog
  FOR EACH ROW EXECUTE FUNCTION audit_refuse_change();
"""
FORBID = """
DROP TRIGGER append_only_rows ON audit_auditlog;
CREATE OR REPLACE FUNCTION audit_refuse_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'The audit log can only be added to.' USING ERRCODE = 'insufficient_privilege';
END $$;
DROP POLICY audit_archive_delete ON audit_auditlog;
DROP POLICY audit_archive_read ON audit_auditlog;
"""


class Migration(migrations.Migration):
    dependencies = [("audit", "0002_remove_user_agent")]

    operations = [migrations.RunSQL(ALLOW, FORBID)]
