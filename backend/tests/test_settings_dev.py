"""Who the development site answers."""

import json
import os
import subprocess
import sys

import pytest
from django.conf import settings

CODE = "import json, config.settings.dev as s; print(json.dumps([s.ALLOWED_HOSTS, s.FRONTEND_URL]))"


def start(address):
    return subprocess.run(
        [sys.executable, "-c", CODE],
        env={**os.environ, "FRONTEND_URL": address, "EMAIL_URL": ""},
        cwd=settings.BASE_DIR,
        capture_output=True,
        text=True,
    )


def test_only_this_computer_by_itself():
    hosts, _ = json.loads(start("http://localhost:5173").stdout)
    assert hosts == ["localhost", "127.0.0.1"]


@pytest.mark.parametrize("host", ["192.168.1.20", "10.0.0.7", "laptop.local"])
def test_also_its_address_in_the_local_network(host):
    hosts, address = json.loads(start(f"http://{host}:5173/").stdout)
    assert hosts == ["localhost", "127.0.0.1", host]
    assert address == f"http://{host}:5173"


@pytest.mark.parametrize("host", ["8.8.8.8", "restaurants.example.com", "[2606:4700::1111]"])
def test_never_a_public_address(host):
    """DEBUG shows the inside of the program to whoever causes an error."""
    done = start(f"http://{host}:5173")
    assert done.returncode != 0
    assert "must be on the local network" in done.stderr
