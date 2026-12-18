from django.db import migrations

# Lets a signed-in person list the restaurants they work at, before choosing one. Policies
# add up, so this one switches itself off whenever a restaurant is set: tenant requests
# must never see rows of other restaurants, even the person's own. It allows reading only.
CREATE = """
CREATE POLICY own_memberships ON access_membership FOR SELECT USING (
  NULLIF(current_setting('app.restaurant_id', true), '') IS NULL
  AND user_id = NULLIF(current_setting('app.user_id', true), '')::uuid
)
"""


class Migration(migrations.Migration):
    dependencies = [("access", "0001_initial")]

    operations = [
        migrations.RunSQL(CREATE, "DROP POLICY own_memberships ON access_membership"),
    ]
