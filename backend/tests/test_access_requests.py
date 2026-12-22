from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.api.access_requests import get_cognito_provisioning_service
from app.auth.dependencies import get_current_admin_user, get_current_user
from app.main import app
from app.models.access_request import AccessRequest, AccessRequestStatus
from app.models.database import Base, get_db
from app.models.user import User, UserRole
from app.services.cognito_provisioning import CognitoProvisioningError


class FakeProvisioningService:
    def __init__(self, fail: bool = False):
        self.fail = fail
        self.calls: list[dict[str, str]] = []

    def provision_user(self, *, email: str, full_name: str) -> str:
        self.calls.append({"email": email, "full_name": full_name})
        if self.fail:
            raise CognitoProvisioningError("Unable to create the Cognito user.")
        return email


def make_client():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_db
    return TestClient(app), engine


def clear_overrides():
    app.dependency_overrides.clear()


def add_admin(engine) -> User:
    with Session(engine) as session:
        admin = User(
            email="admin@example.com",
            cognito_sub="admin-sub",
            password_hash=None,
            first_name="Admin",
            last_name="User",
            role=UserRole.ADMIN.value,
        )
        session.add(admin)
        session.commit()
        session.refresh(admin)
        session.expunge(admin)
        return admin


def submit(client: TestClient, email: str = "customer@example.com"):
    return client.post(
        "/api/access-requests",
        json={
            "full_name": "Customer Person",
            "work_email": email,
            "company": "Example Foods",
        },
    )


def test_public_submission_creates_pending_request_and_normalizes_email():
    client, engine = make_client()
    try:
        response = submit(client, "  Customer@Example.COM ")
        assert response.status_code == 202
        assert "received" in response.json()["message"]

        with Session(engine) as session:
            record = session.query(AccessRequest).one()
            assert record.work_email == "customer@example.com"
            assert record.status == AccessRequestStatus.PENDING.value
            assert record.company == "Example Foods"
    finally:
        clear_overrides()


def test_duplicate_submission_returns_same_neutral_response_without_duplicate():
    client, engine = make_client()
    try:
        first = submit(client)
        second = submit(client)
        assert first.status_code == second.status_code == 202
        assert first.json() == second.json()
        with Session(engine) as session:
            assert session.query(AccessRequest).count() == 1
    finally:
        clear_overrides()


def test_invalid_email_is_rejected():
    client, _ = make_client()
    try:
        response = submit(client, "not-an-email")
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "INVALID_REQUEST"
    finally:
        clear_overrides()


def test_non_admin_cannot_list_requests():
    client, _ = make_client()
    user = User(
        email="user@example.com",
        cognito_sub="user-sub",
        password_hash=None,
        first_name="Normal",
        last_name="User",
        role=UserRole.USER.value,
    )
    app.dependency_overrides[get_current_user] = lambda: user
    try:
        response = client.get("/api/access-requests")
        assert response.status_code == 403
        assert response.json()["detail"]["code"] == "ADMIN_REQUIRED"
    finally:
        clear_overrides()



def test_admin_lists_and_approves_request():
    client, engine = make_client()
    admin = add_admin(engine)
    provisioner = FakeProvisioningService()
    app.dependency_overrides[get_current_admin_user] = lambda: admin
    app.dependency_overrides[get_cognito_provisioning_service] = lambda: provisioner
    try:
        assert submit(client).status_code == 202
        pending = client.get("/api/access-requests?status=PENDING")
        assert pending.status_code == 200
        request_id = pending.json()[0]["id"]

        approved = client.post(f"/api/access-requests/{request_id}/approve")
        assert approved.status_code == 200
        assert approved.json()["status"] == "PROVISIONED"
        assert approved.json()["cognito_username"] == "customer@example.com"
        assert provisioner.calls == [{
            "email": "customer@example.com",
            "full_name": "Customer Person",
        }]

        # Approval is idempotent once provisioning completed.
        second = client.post(f"/api/access-requests/{request_id}/approve")
        assert second.status_code == 200
        assert len(provisioner.calls) == 1
    finally:
        clear_overrides()


def test_failed_provisioning_is_recorded_and_can_be_retried():
    client, engine = make_client()
    admin = add_admin(engine)
    failing = FakeProvisioningService(fail=True)
    app.dependency_overrides[get_current_admin_user] = lambda: admin
    app.dependency_overrides[get_cognito_provisioning_service] = lambda: failing
    try:
        submit(client)
        with Session(engine) as session:
            request_id = session.query(AccessRequest).one().id

        failed = client.post(f"/api/access-requests/{request_id}/approve")
        assert failed.status_code == 503
        assert failed.json()["detail"]["code"] == "COGNITO_PROVISIONING_FAILED"
        with Session(engine) as session:
            assert session.get(AccessRequest, request_id).status == "FAILED"

        working = FakeProvisioningService()
        app.dependency_overrides[get_cognito_provisioning_service] = lambda: working
        retried = client.post(f"/api/access-requests/{request_id}/approve")
        assert retried.status_code == 200
        assert retried.json()["status"] == "PROVISIONED"
    finally:
        clear_overrides()


def test_admin_can_reject_pending_request():
    client, engine = make_client()
    admin = add_admin(engine)
    app.dependency_overrides[get_current_admin_user] = lambda: admin
    try:
        submit(client)
        with Session(engine) as session:
            request_id = session.query(AccessRequest).one().id

        response = client.post(
            f"/api/access-requests/{request_id}/reject",
            json={"reason": "Unable to verify organisation."},
        )
        assert response.status_code == 200
        assert response.json()["status"] == "REJECTED"
        assert response.json()["failure_reason"] == "Unable to verify organisation."
    finally:
        clear_overrides()
