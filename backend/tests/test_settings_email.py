"""Where development sends its emails. Nothing here connects to a mail server."""

import json
import os
import subprocess
import sys

import pytest
from django.conf import settings

CONSOLE = "django.core.mail.backends.console.EmailBackend"
SMTP = "django.core.mail.backends.smtp.EmailBackend"
CODE = """
import json, django
from django.conf import settings
django.setup()
names = ("BACKEND", "HOST", "PORT", "HOST_USER", "HOST_PASSWORD", "USE_TLS")
print(json.dumps({name: getattr(settings, f"EMAIL_{name}") for name in names}))
"""


def email_settings(url):
    """As a new process sees them. Always sets EMAIL_URL, so that backend/.env does not count."""
    environment = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "config.settings.dev",
        "EMAIL_URL": url,
    }
    command = [sys.executable, "-c", CODE]
    done = subprocess.run(
        command, env=environment, cwd=settings.BASE_DIR, capture_output=True, text=True
    )
    return done.returncode, json.loads(done.stdout) if done.returncode == 0 else done.stderr


def test_without_an_address_emails_are_printed():
    code, found = email_settings("")
    assert (code, found["BACKEND"]) == (0, CONSOLE)


def test_with_an_address_emails_are_sent():
    url = "smtp+tls://someone%40example.test:made-up@smtp.example.test:587"
    code, found = email_settings(url)
    assert code == 0
    assert found == {
        "BACKEND": SMTP,
        "HOST": "smtp.example.test",
        "PORT": 587,
        "HOST_USER": "someone@example.test",
        "HOST_PASSWORD": "made-up",
        "USE_TLS": True,
    }


@pytest.mark.parametrize("url", ["nonsense", "mail://someone:made-up@smtp.example.test"])
def test_a_wrong_address_is_noticed_at_the_start(url):
    """Falling back to printing would hide the mistake. The password is not in the message."""
    code, said = email_settings(url)
    assert code != 0
    assert "made-up" not in said
