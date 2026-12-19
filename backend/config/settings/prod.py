from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .base import REDIS_URL, STORAGES, env

ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])

if not REDIS_URL:
    raise ImproperlyConfigured("REDIS_URL is required in production.")

FRONTEND_URL = env("FRONTEND_URL").rstrip("/")
if not FRONTEND_URL.startswith("https://"):
    raise ImproperlyConfigured("FRONTEND_URL must start with https:// in production.")

DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL")
# For example smtp+tls://user:password@smtp.example.com:587
vars().update(env.email_url("EMAIL_URL"))

# Required, so exports never end up somewhere nobody thought about.
STORAGES["private"]["OPTIONS"]["location"] = env("PRIVATE_FILES_ROOT")
MEDIA_ROOT = env("PUBLIC_FILES_ROOT")

# Required, with no default. Too low, and all visitors share the proxy's login limit. Too
# high, and visitors can fake their address.
TRUSTED_PROXY_COUNT = env.int("DJANGO_TRUSTED_PROXY_COUNT")

# TLS ends at the reverse proxy, which must set this header itself and drop any
# copy sent by the client.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
# Browsers accept the __Host- prefix only over HTTPS and only from this exact host, so a
# subdomain cannot plant its own session cookie.
SESSION_COOKIE_NAME = "__Host-sessionid"
CSRF_COOKIE_NAME = "__Host-csrftoken"
DEVICE_COOKIE_NAME = "__Host-device"
# Start low; raise to a year once HTTPS is proven on the real domain.
SECURE_HSTS_SECONDS = env.int("DJANGO_HSTS_SECONDS", default=3600)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool("DJANGO_HSTS_INCLUDE_SUBDOMAINS", default=False)
SECURE_HSTS_PRELOAD = env.bool("DJANGO_HSTS_PRELOAD", default=False)

REQUIRE_TWO_FACTOR = env.bool("REQUIRE_TWO_FACTOR", default=True)

# One line of JSON for each event, on standard error, where every log collector finds it.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"json": {"()": "apps.core.logs.JsonFormatter"}},
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "json"},
        "nowhere": {"class": "logging.NullHandler"},
    },
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        "django": {"handlers": ["console"], "level": "INFO", "propagate": False},
        # Strangers asking for other host names are daily noise, not our problem.
        # Not an empty list: Python then prints them anyway, as a last resort.
        "django.security.DisallowedHost": {"handlers": ["nowhere"], "propagate": False},
    },
}
