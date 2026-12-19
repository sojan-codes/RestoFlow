from django.db import migrations

# Platform staff find the tickets of every restaurant. Reading only, only this table, never
# while a restaurant is set, and only for someone who works for the platform at this moment.
CREATE = """
CREATE POLICY platform_tickets ON support_supportticket FOR SELECT USING (
  NULLIF(current_setting('app.restaurant_id', true), '') IS NULL
  AND EXISTS (
    SELECT 1 FROM platform_admin_platformstaff staff
    WHERE staff.is_active
      AND staff.user_id = NULLIF(current_setting('app.platform_user_id', true), '')::uuid
  )
)
"""


class Migration(migrations.Migration):
    dependencies = [("support", "0001_initial"), ("platform_admin", "0001_initial")]

    operations = [
        migrations.RunSQL(CREATE, "DROP POLICY platform_tickets ON support_supportticket"),
    ]
