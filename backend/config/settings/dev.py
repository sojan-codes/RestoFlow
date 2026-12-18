from .base import *  # noqa: F403

DEBUG = True
ALLOW_SIMULATED_PAYMENTS = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
# Emails, including their links, appear in the worker's terminal.
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
