from django.conf import settings
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView

api_v1 = [
    path("", include("apps.core.urls")),
    path("", include("apps.tenancy.urls")),
]

urlpatterns = [
    path("api/v1/", include(api_v1)),
]

if settings.DEBUG:
    urlpatterns += [path("api/schema/", SpectacularAPIView.as_view(), name="schema")]
