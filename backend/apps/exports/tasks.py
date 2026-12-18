from django_tasks import task

from . import services


@task()
def generate_export(restaurant_id, export_id):
    services.generate(restaurant_id, export_id)


@task()
def delete_export(restaurant_id, export_id):
    services.expire(restaurant_id, export_id)
