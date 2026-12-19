from .base import *  # noqa: F403
from .base import env

DEBUG = True
ALLOW_SIMULATED_PAYMENTS = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
if env("EMAIL_URL", default=""):
    # Really sent, with the same setting as in production. Demo addresses then bounce.
    vars().update(env.email_url("EMAIL_URL"))
else:
    # Emails, including their links, appear in the worker's terminal.
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
