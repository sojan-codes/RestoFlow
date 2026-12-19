from django.db import migrations

# The only tables that rms_archiver may touch. Where the role is made later, run these two
# statements by hand (docs/DEPLOYMENT.md, section 2).
GRANT = """
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rms_archiver') THEN
    GRANT SELECT, INSERT, DELETE ON audit_auditlog TO rms_archiver;
    GRANT SELECT ON platform_admin_platformsettings TO rms_archiver;
  END IF;
END $$;
"""
REVOKE = """
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rms_archiver') THEN
    REVOKE ALL ON audit_auditlog FROM rms_archiver;
    REVOKE ALL ON platform_admin_platformsettings FROM rms_archiver;
  END IF;
END $$;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("audit", "0003_archiver"),
        ("platform_admin", "0003_platformsettings_last_housekeeping_at"),
    ]

    operations = [migrations.RunSQL(GRANT, REVOKE)]
