from unittest.mock import patch

import pytest
from channels.testing import WebsocketCommunicator
from django.db import OperationalError

from config.asgi import application


@pytest.mark.django_db
def test_health_is_public_and_reports_database(client):
    response = client.get("/api/v1/health/")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": True}


@pytest.mark.django_db
def test_health_returns_503_without_leaking_details(client):
    with patch("apps.core.views.connection.cursor", side_effect=OperationalError("host=secret")):
        response = client.get("/api/v1/health/")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": False}


def socket(origin):
    return WebsocketCommunicator(
        application, "/ws/health/", headers=[(b"origin", origin), (b"host", b"localhost")]
    )


async def test_websocket_round_trips_through_channel_layer():
    ws = socket(b"http://localhost")
    connected, _ = await ws.connect()
    assert connected
    assert await ws.receive_json_from() == {"type": "health", "status": "ok"}
    await ws.disconnect()


async def test_websocket_rejects_foreign_origin():
    ws = socket(b"https://evil.example")
    connected, _ = await ws.connect()
    assert not connected
