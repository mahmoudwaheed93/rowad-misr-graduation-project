from fastapi.testclient import TestClient
from langchain_core.documents import Document
from app.main import app
import app.api.routes as routes_mod

client = TestClient(app)


def test_search_route_validation_rejects_empty_body():
    response = client.post("/api/v1/search", json={})
    assert response.status_code == 422


def test_search_route_with_mocked_retrieval(monkeypatch):
    sample_doc = Document(
        page_content="Modern 3BR apartment in New Cairo",
        metadata={
            "property_id": "TEST-1",
            "title": "Modern 3BR Apartment",
            "location": "New Cairo",
            "price": 6500000.0,
            "bedrooms": 3,
            "area_sqm": 165.0,
            "source": "Nawy",
            "relevance_score": 0.91,
        },
    )
    monkeypatch.setattr(routes_mod, "retrieve_properties", lambda **kwargs: [sample_doc])
    response = client.post("/api/v1/search", json={"query": "3 bedroom New Cairo", "k": 3})
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["property_id"] == "TEST-1"
    assert data[0]["relevance_score"] == 0.91


def test_chat_route_returns_properties_and_steps(monkeypatch):
    monkeypatch.setattr(
        routes_mod,
        "run_agent_chat",
        lambda message, session_id: {
            "answer": "Here is a matching apartment.",
            "properties": [
                {
                    "property_id": "PROP-99",
                    "title": "New Cairo Residence",
                    "price": 5900000.0,
                    "source": "Aqarmap",
                }
            ],
            "steps": ["Analyze Query", "Tool: search_egypt_properties"],
        },
    )
    response = client.post(
        "/api/v1/chat",
        json={"message": "Find an apartment in New Cairo", "session_id": "s1"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "Here is a matching apartment."
    assert len(body["properties"]) == 1
    assert body["properties"][0]["property_id"] == "PROP-99"
    assert "Analyze Query" in body["steps"]
