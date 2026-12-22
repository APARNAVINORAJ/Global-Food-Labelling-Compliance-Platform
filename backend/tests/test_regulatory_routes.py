from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_unsupported_regulatory_country():
    response = client.get("/api/v1/regulations/XX")

    assert response.status_code == 400
    assert "not currently supported" in response.json()["detail"]