from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_health_returns_200():
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] in {"ok", "degraded"}
    assert body["service"] == "Aqar-AI"
    assert "qdrant" in body


def test_orders_endpoint_returns_list():
    response = client.get("/api/v1/orders")
    assert response.status_code == 200
    assert isinstance(response.json().get("orders"), list)
