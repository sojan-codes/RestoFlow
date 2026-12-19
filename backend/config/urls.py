from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView

api_v1 = [
    path("", include("apps.core.urls")),
    path("", include("apps.accounts.urls")),
    path("", include("apps.tenancy.urls")),
    path("", include("apps.access.urls")),
    path("", include("apps.platform_admin.urls")),
    path("", include("apps.applications.urls")),
    path("", include("apps.exports.urls")),
    path("", include("apps.menu.urls")),
    path("", include("apps.tables.urls")),
    path("", include("apps.orders.urls")),
    path("discover/", include("apps.discovery.urls")),
    path("", include("apps.billing.urls")),
    path("", include("apps.notifications.urls")),
    path("", include("apps.inventory.urls")),
    path("", include("apps.workforce.urls")),
    path("", include("apps.engagement.urls")),
    path("", include("apps.messaging.urls")),
    path("", include("apps.support.urls")),
    path("", include("apps.website.urls")),
    path("", include("apps.reports.urls")),
]

urlpatterns = [
    path("api/v1/", include(api_v1)),
]

# Used when DEBUG is off, for errors that never reach an API view.
handler404 = "apps.core.errors.not_found"
handler500 = "apps.core.errors.server_error"

if settings.DEBUG:
    urlpatterns += [
        path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
        # In production the web server publishes these files.
        *static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT),
    ]
