from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from app.api.compliance import get_compliance_ai_service
from app.auth.dependencies import get_current_user
from app.main import app
from app.models.user import User
from app.services.integration_fixtures import IntegrationFixtureService


client = TestClient(app)


@pytest.fixture(autouse=True)
def authenticated_user():
    app.dependency_overrides[get_current_user] = lambda: User(
        id="11111111-1111-1111-1111-111111111111",
        email="label@example.com",
        cognito_sub="label-user",
        password_hash=None,
        first_name="Label",
        last_name="User",
        is_active=True,
    )
    app.dependency_overrides[get_compliance_ai_service] = IntegrationFixtureService
    yield
    app.dependency_overrides.clear()


def create_test_image_bytes():
    image = Image.new("RGB", (10, 10))
    image_bytes = BytesIO()
    image.save(image_bytes, format="PNG")
    image_bytes.seek(0)

    return image_bytes


def test_manual_food_label_input():
    response = client.post(
        "/api/labelling/manual",
        json={
            "product_name": "   Chocolate   Biscuits   ",
            "country_code": "au",
            "ingredients": [
                "Wheat Flour",
                " Sugar ",
                "sugar",
            ],
            "allergens": [
                "Milk",
                " milk ",
            ],
        },
    )

    assert response.status_code == 200

    data = response.json()["data"]

    assert data["product_name"] == "Chocolate Biscuits"
    assert data["country_code"] == "AU"
    assert data["ingredients"] == [
        "Wheat Flour",
        "Sugar",
    ]
    assert data["allergens"] == ["Milk"]
    assert data["source_type"] == "manual"


def test_valid_image_upload():
    image_bytes = create_test_image_bytes()

    response = client.post(
        "/api/labelling/image",
        files={
            "file": (
                "test-label.png",
                image_bytes,
                "image/png",
            )
        },
        data={
            "country_code": "au",
        },
    )

    assert response.status_code == 200

    data = response.json()
    assert len(data) == 10
    assert data["product_name"] == ""


def test_invalid_image_type():
    response = client.post(
        "/api/labelling/image",
        files={
            "file": (
                "test.txt",
                BytesIO(b"not an image"),
                "text/plain",
            )
        },
        data={
            "country_code": "AU",
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"] == {
        "code": "INVALID_REQUEST",
        "message": "Only JPG, JPEG, PNG and WebP image files are supported.",
    }


def test_invalid_image_content():
    response = client.post(
        "/api/labelling/image",
        files={
            "file": (
                "fake.png",
                BytesIO(b"this is not really an image"),
                "image/png",
            )
        },
        data={
            "country_code": "AU",
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"] == {
        "code": "INVALID_REQUEST",
        "message": "The uploaded file is not a valid image.",
    }


def test_invalid_document_type():
    response = client.post(
        "/api/labelling/document",
        files={
            "file": (
                "test.txt",
                BytesIO(b"test document"),
                "text/plain",
            )
        },
        data={
            "country_code": "AU",
        },
    )

    assert response.status_code == 400
    assert (
        response.json()["detail"]
        == "Only PDF and DOCX documents are supported."
    )
