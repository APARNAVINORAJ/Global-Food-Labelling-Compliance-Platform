from unittest.mock import MagicMock

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.main import app
from app.models.database import get_db


client = TestClient(app)


def test_health_check():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy",
        "application": "running",
    }


def test_database_health_check():
    mock_db = MagicMock()

    def override_get_db():
        yield mock_db

    app.dependency_overrides[get_db] = override_get_db

    try:
        response = client.get("/health/db")

        assert response.status_code == 200
        assert response.json() == {
            "status": "healthy",
            "database": "connected",
        }

        mock_db.execute.assert_called_once()

    finally:
        app.dependency_overrides.clear()


def test_database_health_check_returns_503_when_database_unavailable():
    mock_db = MagicMock()

    mock_db.execute.side_effect = OperationalError(
        "SELECT 1",
        {},
        Exception("Database unavailable"),
    )

    def override_get_db():
        yield mock_db

    app.dependency_overrides[get_db] = override_get_db

    try:
        response = client.get("/health/db")

        assert response.status_code == 503
        assert response.json() == {
            "detail": "Database connection unavailable."
        }

    finally:
        app.dependency_overrides.clear()


def test_root():
    response = client.get("/")

    assert response.status_code == 200
    assert response.json() == {
        "status": "success",
        "message": "Global Food Labelling Compliance API is running",
    }