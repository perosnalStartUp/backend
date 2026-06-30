from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def test_health_endpoint_returns_ok() -> None:
    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.headers["x-request-id"].startswith("req_")
    assert response.json()["status"] == "ok"


def test_api_v1_health_endpoint_returns_ok() -> None:
    client = TestClient(app)

    response = client.get("/api/v1/health", headers={"X-Request-ID": "req_test"})

    assert response.status_code == 200
    assert response.headers["x-request-id"] == "req_test"
    assert response.json()["appName"] == "personal-lora-backend"


def test_404_uses_error_envelope() -> None:
    client = TestClient(app)

    response = client.get("/missing")

    body = response.json()
    assert response.status_code == 404
    assert body["error"]["code"] == "NOT_FOUND"
    assert body["requestId"].startswith("req_")
