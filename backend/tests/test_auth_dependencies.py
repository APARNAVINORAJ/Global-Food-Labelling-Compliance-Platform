from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models.database import Base, get_db
from app.models.user import User

from app.auth.cognito import (
    CognitoAuthenticationError,
    CognitoTokenVerifier,
)
from app.auth.dependencies import (
    get_cognito_user_info_service,
    get_current_cognito_claims,
    get_token_verifier,
    get_current_user,
)


app = FastAPI()


@app.get("/protected")
def protected_route(
    claims: dict = Depends(get_current_cognito_claims),
):
    return {
        "sub": claims["sub"],
    }


class FakeValidVerifier:
    def verify_access_token(self, token: str):
        assert token == "valid-token"

        return {
            "sub": "cognito-user-123",
            "email": "authenticated@example.com",
            "given_name": "Authenticated",
            "family_name": "User",
            "client_id": "test-client",
            "token_use": "access",
            "cognito:groups": ["User"],
        }


class FakeInvalidVerifier:
    def verify_access_token(self, token: str):
        raise CognitoAuthenticationError(
            "Invalid or expired Cognito token."
        )


class FakeValidVerifierWithoutEmail:
    def verify_access_token(self, token: str):
        assert token == "valid-token"
        return {
            "sub": "cognito-user-without-email-123",
            "client_id": "test-client",
            "token_use": "access",
            "cognito:groups": ["User"],
        }


class FakeVerifierWithoutApprovedGroup:
    def verify_access_token(self, token: str):
        return {
            "sub": "unapproved-user",
            "email": "unapproved@example.com",
            "client_id": "test-client",
            "token_use": "access",
        }


class FakeAdminVerifier:
    def verify_access_token(self, token: str):
        return {
            "sub": "admin-user",
            "email": "admin@example.com",
            "given_name": "Admin",
            "family_name": "User",
            "client_id": "test-client",
            "token_use": "access",
            "cognito:groups": ["Admin"],
        }


class FakeUserInfoService:
    def get_attributes(self, access_token: str):
        assert access_token == "valid-token"
        return {
            "email": "resolved@example.com",
            "given_name": "Resolved",
            "family_name": "User",
        }


client = TestClient(app)


def test_missing_authorization_header_returns_401():
    app.dependency_overrides[get_token_verifier] = (
        lambda: FakeValidVerifier()
    )

    response = client.get("/protected")

    assert response.status_code == 401
    assert response.json() == {
        "detail": {
            "code": "UNAUTHENTICATED",
            "message": "Authentication required.",
        }
    }

    app.dependency_overrides.clear()


def test_valid_bearer_token_allows_request():
    app.dependency_overrides[get_token_verifier] = (
        lambda: FakeValidVerifier()
    )

    response = client.get(
        "/protected",
        headers={
            "Authorization": "Bearer valid-token",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "sub": "cognito-user-123",
    }

    app.dependency_overrides.clear()


def test_invalid_bearer_token_returns_401():
    app.dependency_overrides[get_token_verifier] = (
        lambda: FakeInvalidVerifier()
    )

    response = client.get(
        "/protected",
        headers={
            "Authorization": "Bearer invalid-token",
        },
    )

    assert response.status_code == 401
    assert response.json() == {
        "detail": {
            "code": "UNAUTHENTICATED",
            "message": "Invalid or expired Cognito token.",
        }
    }

    app.dependency_overrides.clear()


def create_auth_test_database():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(engine)

    return engine


def test_authenticated_cognito_user_resolves_to_database_user():
    engine = create_auth_test_database()

    with Session(engine) as session:
        user = User(
            email="authenticated@example.com",
            cognito_sub="cognito-user-123",
            password_hash=None,
            first_name="Authenticated",
            last_name="User",
        )

        session.add(user)
        session.commit()

    def override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_token_verifier] = (
        lambda: FakeValidVerifier()
    )
    app.dependency_overrides[get_db] = override_db

    @app.get("/current-user")
    def current_user(
        user: User = Depends(get_current_user),
    ):
        return {
            "id": user.id,
            "email": user.email,
            "cognito_sub": user.cognito_sub,
        }

    response = client.get(
        "/current-user",
        headers={
            "Authorization": "Bearer valid-token",
        },
    )

    assert response.status_code == 200
    assert response.json()["email"] == "authenticated@example.com"
    assert response.json()["cognito_sub"] == "cognito-user-123"

    app.dependency_overrides.clear()


def test_unknown_cognito_user_is_provisioned():
    engine = create_auth_test_database()

    def override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_token_verifier] = (
        lambda: FakeValidVerifier()
    )
    app.dependency_overrides[get_db] = override_db

    @app.get("/unknown-user")
    def unknown_user(
        user: User = Depends(get_current_user),
    ):
        return {"id": user.id}

    response = client.get(
        "/unknown-user",
        headers={
            "Authorization": "Bearer valid-token",
        },
    )

    assert response.status_code == 200
    assert response.json()["id"]

    app.dependency_overrides.clear()


def test_unknown_user_resolves_email_from_cognito_user_info():
    engine = create_auth_test_database()

    def override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_token_verifier] = (
        lambda: FakeValidVerifierWithoutEmail()
    )
    app.dependency_overrides[get_cognito_user_info_service] = FakeUserInfoService
    app.dependency_overrides[get_db] = override_db

    @app.get("/user-with-resolved-email")
    def user_with_resolved_email(
        user: User = Depends(get_current_user),
    ):
        return {
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
        }

    response = client.get(
        "/user-with-resolved-email",
        headers={"Authorization": "Bearer valid-token"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "email": "resolved@example.com",
        "first_name": "Resolved",
        "last_name": "User",
    }

    app.dependency_overrides.clear()


def test_inactive_cognito_user_returns_403():
    engine = create_auth_test_database()

    with Session(engine) as session:
        user = User(
            email="inactive@example.com",
            cognito_sub="cognito-user-123",
            password_hash=None,
            first_name="Inactive",
            last_name="User",
            is_active=False,
        )

        session.add(user)
        session.commit()

    def override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_token_verifier] = (
        lambda: FakeValidVerifier()
    )
    app.dependency_overrides[get_db] = override_db

    @app.get("/inactive-user")
    def inactive_user(
        user: User = Depends(get_current_user),
    ):
        return {"id": user.id}

    response = client.get(
        "/inactive-user",
        headers={
            "Authorization": "Bearer valid-token",
        },
    )

    assert response.status_code == 403
    assert response.json() == {
        "detail": {
            "code": "USER_INACTIVE",
            "message": "User account is inactive.",
        }
    }

    app.dependency_overrides.clear()


def test_valid_token_without_approved_group_returns_403():
    engine = create_auth_test_database()

    def override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_token_verifier] = lambda: FakeVerifierWithoutApprovedGroup()
    app.dependency_overrides[get_db] = override_db

    @app.get("/unapproved-user")
    def unapproved_user(user: User = Depends(get_current_user)):
        return {"id": user.id}

    try:
        response = client.get(
            "/unapproved-user",
            headers={"Authorization": "Bearer valid-token"},
        )
        assert response.status_code == 403
        assert response.json()["detail"]["code"] == "ACCESS_NOT_APPROVED"
    finally:
        app.dependency_overrides.clear()


def test_admin_group_provisions_local_admin_role():
    engine = create_auth_test_database()

    def override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_token_verifier] = lambda: FakeAdminVerifier()
    app.dependency_overrides[get_db] = override_db

    @app.get("/admin-user")
    def admin_user(user: User = Depends(get_current_user)):
        return {"role": user.role}

    try:
        response = client.get(
            "/admin-user",
            headers={"Authorization": "Bearer valid-token"},
        )
        assert response.status_code == 200
        assert response.json() == {"role": "ADMIN"}
    finally:
        app.dependency_overrides.clear()
