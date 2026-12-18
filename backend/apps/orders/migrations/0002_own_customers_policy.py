from django.db import migrations

# Like own_memberships in apps/access: people may find their own customer rows at every
# restaurant, to see their past orders. Reading only, and never while a restaurant is set.
CREATE = """
CREATE POLICY own_customers ON orders_customer FOR SELECT USING (
  NULLIF(current_setting('app.restaurant_id', true), '') IS NULL
  AND user_id = NULLIF(current_setting('app.user_id', true), '')::uuid
)
"""


class Migration(migrations.Migration):
    dependencies = [("orders", "0001_initial")]

    operations = [
        migrations.RunSQL(CREATE, "DROP POLICY own_customers ON orders_customer"),
    ]
