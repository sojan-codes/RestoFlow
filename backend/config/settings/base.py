"""Settings shared by every environment. Secrets come only from the environment."""

from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parents[2]

env = environ.Env()
env.read_env(BASE_DIR / ".env")  # No-op when the file is absent; real env vars win.

SECRET_KEY = env("DJANGO_SECRET_KEY")
# Earlier keys, after a change. They open what was closed with them, and close nothing new.
SECRET_KEY_FALLBACKS = env.list("DJANGO_SECRET_KEY_FALLBACKS", default=[])
DEBUG = False
ALLOWED_HOSTS: list[str] = []

# django.contrib.admin is left out on purpose: its superuser bypasses tenant scoping
# and the audit log. See docs/ARCHITECTURE.md, decision D8.
INSTALLED_APPS = [
    "daphne",  # Must be first: replaces runserver with an ASGI one.
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "channels",
    "rest_framework",
    "drf_spectacular",
    "django_tasks",
    "django_tasks_db",
    "apps.core",
    "apps.audit",
    "apps.accounts",
    "apps.tenancy",
    "apps.access",
    "apps.platform_admin",
    "apps.applications",
    "apps.exports",
    "apps.menu",
    "apps.tables",
    "apps.orders",
    "apps.discovery",
    "apps.billing",
    "apps.notifications",
    "apps.inventory",
    "apps.workforce",
    "apps.engagement",
    "apps.messaging",
    "apps.support",
    "apps.website",
    "apps.reports",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.audit.middleware.AuditDenialsMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {"default": env.db("DATABASE_URL")}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Without REDIS_URL, real-time events only reach clients of the same process.
# That is fine for development; production settings require Redis.
REDIS_URL = env("REDIS_URL", default="")
if REDIS_URL:
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            # Waiting for a message takes up to 5 seconds (brpop_timeout in channels_redis), and
            # redis-py gives up on any answer after 5 seconds by default. Then every quiet
            # connection broke. A limit is still needed, to notice a server that is gone.
            "CONFIG": {"hosts": [{"address": REDIS_URL, "socket_timeout": 20}]},
        }
    }
else:
    CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}

AUTH_USER_MODEL = "accounts.User"
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
_VALIDATORS = "django.contrib.auth.password_validation"
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": f"{_VALIDATORS}.UserAttributeSimilarityValidator",
        "OPTIONS": {"user_attributes": ("email", "full_name")},
    },
    {"NAME": f"{_VALIDATORS}.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": f"{_VALIDATORS}.CommonPasswordValidator"},
]

# How long a sign-in lasts, however much it is used. Covers one long working day.
SESSION_COOKIE_AGE = env.int("DJANGO_SESSION_SECONDS", default=12 * 60 * 60)
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
# Scripts get the token from /api/v1/auth/csrf/ instead of reading the cookie.
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Lax"
DEVICE_COOKIE_NAME = "device"  # See apps/accounts/login_limits.py.
X_FRAME_OPTIONS = "DENY"

PASSWORD_RESET_TIMEOUT = 60 * 60
REGISTRATION_TIMEOUT = 24 * 60 * 60

# Proxies in front of the app that we control. See apps.core.ratelimit.client_address.
TRUSTED_PROXY_COUNT = env.int("DJANGO_TRUSTED_PROXY_COUNT", default=0)

# Where links in emails point.
FRONTEND_URL = env("FRONTEND_URL", default="http://localhost:5173").rstrip("/")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="noreply@localhost")
EMAIL_TIMEOUT = 10

# Jobs are rows in PostgreSQL, run by "manage.py db_worker".
TASKS = {"default": {"BACKEND": "django_tasks_db.DatabaseBackend"}}

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["apps.core.authentication.CsrfSessionAuthentication"],
    # Deny by default. Every public endpoint opts out explicitly and is listed in
    # tests/test_api_defaults.py.
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "EXCEPTION_HANDLER": "apps.core.errors.exception_handler",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Restaurant Management Platform API",
    "VERSION": "0.1.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "ENUM_NAME_OVERRIDES": {
        "HealthStatusEnum": ["ok", "unavailable"],
        "RestaurantStatusEnum": "apps.tenancy.models.Restaurant.Status",
        "PlatformRoleEnum": "apps.platform_admin.models.PlatformStaff.Role",
        "AppointableRoleEnum": ["admin", "support"],
        "MembershipStatusEnum": "apps.access.models.Membership.Status",
        "OwnershipChangeStatusEnum": "apps.access.models.OwnershipChange.Status",
        "ApplicationStatusEnum": "apps.applications.models.RestaurantApplication.Status",
        "ExportStatusEnum": "apps.exports.models.DataExport.Status",
        "OwnershipKindEnum": "apps.access.models.OwnershipChange.Kind",
        "VisitKindEnum": "apps.orders.models.TableSession.Kind",
        "WaiterCallReasonEnum": "apps.orders.models.WaiterCall.Reason",
        "OrderStatusEnum": "apps.orders.models.Order.Status",
        "OrderItemStatusEnum": "apps.orders.models.OrderItem.Status",
        "BillStatusEnum": "apps.billing.models.Bill.Status",
        "PaymentStatusEnum": "apps.billing.models.Payment.Status",
        "PaymentMethodEnum": "apps.billing.models.Payment.Method",
        "RecordedMethodEnum": ["cash", "card"],
        "TicketStatusEnum": "apps.support.models.SupportTicket.Status",
        "AccessGrantStatusEnum": "apps.support.models.AccessGrant.Status",
        "SupportAreaEnum": "apps.support.models.AccessGrant.Area",
        "ConversationHandlerEnum": "apps.messaging.models.Conversation.Handler",
        "ReservationStatusEnum": "apps.engagement.models.Reservation.Status",
        "ReservationStepEnum": ["confirmed", "declined", "cancelled", "seated", "no_show"],
        "ComplaintStatusEnum": "apps.engagement.models.Complaint.Status",
        "ReductionKindEnum": "apps.billing.models.Reduction.Kind",
        "SimulatedStatusEnum": "apps.billing.models.SimulatedCharge.Status",
        "SimulatedOutcomeEnum": ["paid", "refused"],
        "RestaurantPermissionEnum": "apps.access.serializers.PERMISSION_CHOICES",
        "PlatformPermissionEnum": "apps.platform_admin.serializers.PERMISSION_CHOICES",
    },
}

# Pretend payments, for development and demonstrations. Off unless asked for, so a real
# restaurant cannot mistake them for money. A restaurant must also switch them on itself.
ALLOW_SIMULATED_PAYMENTS = env.bool("ALLOW_SIMULATED_PAYMENTS", default=False)

# Platform staff and restaurant owners must then use a second factor. On in production.
REQUIRE_TWO_FACTOR = env.bool("REQUIRE_TWO_FACTOR", default=False)

# For an installation that belongs to one restaurant: no applications and no marketplace.
SINGLE_RESTAURANT = env.bool("SINGLE_RESTAURANT", default=False)

# Who hears of problems found by "manage.py check_system --mail".
ALERT_EMAIL = env("ALERT_EMAIL", default="")

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"  # Stored and computed in UTC; branches carry their own display timezone.
USE_TZ = True
STATIC_URL = "static/"

# Pictures uploaded by restaurants. Public: the web server publishes this folder.
MEDIA_URL = "/media/"
MEDIA_ROOT = env("PUBLIC_FILES_ROOT", default=str(BASE_DIR.parent / ".local" / "public"))

# Files that are never served directly. The web server and the job worker must both reach
# them, so on several machines this needs shared storage.
PRIVATE_FILES_ROOT = env("PRIVATE_FILES_ROOT", default=str(BASE_DIR.parent / ".local" / "private"))
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    "private": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {
            "location": PRIVATE_FILES_ROOT,
            "file_permissions_mode": 0o600,
            "directory_permissions_mode": 0o700,
        },
    },
}
