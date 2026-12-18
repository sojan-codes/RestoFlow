from django_tasks import task


@task()
def refresh_listing(restaurant_id):
    """Queue this whenever something changes that the marketplace shows."""
    from .services import refresh

    refresh(restaurant_id)
