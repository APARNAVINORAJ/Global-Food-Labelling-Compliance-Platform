from fastapi.testclient import TestClient

from app.auth.dependencies import (
    get_current_user,
    get_token_verifier,
)
from app.main import app
from app.models.user import User


client = TestClient(app)


class FakeTokenVerifier:
    def verify_access_token(self, token: str):
        return {
            "sub": "cognito-user-123",
            "token_use": "access",
            "client_id": "test-client",
        }


def test_chat_router():
    response = client.get("/api/chat")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "module": "chat",
    }


def test_compliance_router():
    response = client.get("/api/compliance")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "module": "compliance",
    }


def test_labelling_router():
    response = client.get("/api/labelling")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "module": "labelling",
    }


def test_nutrition_router():
    response = client.get("/api/nutrition")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "module": "nutrition",
    }


def test_compliance_me_requires_authentication():
    app.dependency_overrides[get_token_verifier] = (
        lambda: FakeTokenVerifier()
    )

    try:
        response = client.get("/api/compliance/me")

        assert response.status_code == 401
        assert response.json() == {
            "detail": {
                "code": "UNAUTHENTICATED",
                "message": "Authentication required.",
            }
        }

    finally:
        app.dependency_overrides.clear()


def test_compliance_me_returns_authenticated_user():
    test_user = User(
        email="authenticated@example.com",
        cognito_sub="cognito-user-123",
        password_hash=None,
        first_name="Authenticated",
        last_name="User",
        role="USER",
    )

    def override_current_user():
        return test_user

    app.dependency_overrides[get_current_user] = override_current_user

    try:
        response = client.get("/api/compliance/me")

        assert response.status_code == 200
        assert response.json()["email"] == "authenticated@example.com"
        assert response.json()["cognito_sub"] == "cognito-user-123"
        assert response.json()["role"] == "USER"

    finally:
        app.dependency_overrides.clear()
