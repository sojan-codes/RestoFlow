from ipaddress import ip_address
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .base import FRONTEND_URL, env

DEBUG = True
ALLOW_SIMULATED_PAYMENTS = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]


def _is_nearby(host):
    try:
        return ip_address(host).is_private
    except ValueError:
        return host.endswith(".local")


# To try the site on a phone in the same network, FRONTEND_URL holds this computer's address
# there. Never a public one: these settings show every detail of an error to anyone.
_host = urlsplit(FRONTEND_URL).hostname or ""
if _host not in ALLOWED_HOSTS:
    if not _is_nearby(_host):
        raise ImproperlyConfigured("In development FRONTEND_URL must be on the local network.")
    ALLOWED_HOSTS.append(_host)

if env("EMAIL_URL", default=""):
    # Really sent, with the same setting as in production. Demo addresses then bounce.
    vars().update(env.email_url("EMAIL_URL"))
else:
    # Emails, including their links, appear in the worker's terminal.
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
