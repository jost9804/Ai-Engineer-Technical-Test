import pytest
from fastapi.testclient import TestClient

from api.main import app
from db import session

client = TestClient(app)


def test_health_ok_when_database_is_up(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(session, "database_is_up", lambda: True)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_health_reports_database_down(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(session, "database_is_up", lambda: False)

    response = client.get("/health")

    assert response.status_code == 503
    assert response.json()["database"] == "down"
