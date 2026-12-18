from django.apps import AppConfig
from django.db.backends.signals import connection_created


class TenancyConfig(AppConfig):
    name = "apps.tenancy"

    def ready(self):
        from .role_guard import refuse_unsafe_role

        connection_created.connect(refuse_unsafe_role, dispatch_uid="tenancy.refuse_unsafe_role")
