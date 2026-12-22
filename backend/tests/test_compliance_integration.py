from io import BytesIO
from types import SimpleNamespace

from fastapi.testclient import TestClient
from PIL import Image

from app.api.compliance import (
    get_access_service,
    get_compliance_ai_service,
    get_persistence_service,
)
from app.auth.dependencies import get_current_user
from app.main import app
from app.models.database import get_db
from app.models.user import User
from app.services.access_control import UsageLimitExceededError
from app.services.ai.protocol import ComplianceAiService
from app.services.ai.service import AiComplianceService
from app.services.integration_errors import (
    IntegrationModelUnavailableError,
    IntegrationRetrievalUnavailableError,
)
from app.services.integration_fixtures import IntegrationFixtureService


client = TestClient(app)
TEST_USER_ID = "11111111-1111-1111-1111-111111111111"
TEST_RECORD_ID = "22222222-2222-2222-2222-222222222222"


class FakeAccessService:
    def __init__(self, unlimited: bool = False):
        self.recorded = 0
        self.unlimited = unlimited

    def check_access(self, db, user_id):
        return {
            "allowed": True,
            "plan": "PREMIUM" if self.unlimited else "FREE",
            "remaining_queries": None if self.unlimited else 5,
        }

    def record_successful_query(self, db, user_id):
        self.recorded += 1
        return {
            "plan": "PREMIUM" if self.unlimited else "FREE",
            "remaining_queries": None if self.unlimited else 4,
        }


class QuotaExceededService(FakeAccessService):
    def check_access(self, db, user_id):
        raise UsageLimitExceededError("Free plan limit reached.")


class FakePersistenceService:
    def __init__(self):
        self.saved = []

    def save_contract_result(self, **kwargs):
        self.saved.append(kwargs)
        return SimpleNamespace(id=TEST_RECORD_ID)


class BrokenFixtureService(IntegrationFixtureService):
    def __init__(self, error):
        self.error = error

    def check_label(self, request):
        raise self.error


class CapturingAIService(IntegrationFixtureService):
    def __init__(self):
        self.answer_top_k = None
        self.image_bytes = None
        self.media_type = None

    def answer(self, question, jurisdiction, top_k):
        self.answer_top_k = top_k
        return super().answer(question, jurisdiction, top_k)

    def extract_label(self, image_bytes, media_type):
        self.image_bytes = image_bytes
        self.media_type = media_type
        return super().extract_label(image_bytes, media_type)


class InsufficientEvidenceService(IntegrationFixtureService):
    def check_label(self, request):
        result = super().check_label(request)
        return result.model_copy(update={"insufficient_evidence": True})

    def answer(self, question, jurisdiction, top_k):
        result = super().answer(question, jurisdiction, top_k)
        return result.model_copy(
            update={
                "answer": "The available evidence is insufficient.",
                "citations": [],
                "insufficient_evidence": True,
            }
        )


class BrokenExtractionService(IntegrationFixtureService):
    def extract_label(self, image_bytes, media_type):
        raise IntegrationModelUnavailableError("Vision model unavailable.")


def _user():
    return User(
        id=TEST_USER_ID,
        email="integration@example.com",
        cognito_sub="integration-cognito-user",
        password_hash=None,
        first_name="Integration",
        last_name="User",
        role="USER",
        is_active=True,
    )


def _db():
    yield object()


def _install_overrides(access=None, persistence=None):
    access = access or FakeAccessService()
    persistence = persistence or FakePersistenceService()
    app.dependency_overrides[get_current_user] = _user
    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_access_service] = lambda: access
    app.dependency_overrides[get_persistence_service] = lambda: persistence
    app.dependency_overrides[get_compliance_ai_service] = IntegrationFixtureService
    return access, persistence


def test_production_dependency_uses_real_ai_service_behind_protocol():
    get_compliance_ai_service.cache_clear()
    service = get_compliance_ai_service()
    assert isinstance(service, AiComplianceService)
    assert isinstance(service, ComplianceAiService)
    assert service is get_compliance_ai_service()


def test_label_contract_returns_all_status_paths_and_records_usage():
    access, persistence = _install_overrides()
    try:
        response = client.post(
            "/api/compliance/analyse",
            json={
                "jurisdiction": "FSANZ",
                "product_name": "Muesli",
                "business_name_address": "Acme Foods, Melbourne",
                "ingredient_list": "Oats, sugar, almonds",
                "allergen_declaration": "Contains almonds",
                "nutrition_information": "",
                "country_of_origin": "Made in Australia",
                "storage_instructions": "Store in a cool place",
                "net_weight_volume": "500 g",
                "date_marking": "Best before 12/2026",
                "lot_identification": "L123",
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["record_id"] == TEST_RECORD_ID
        assert body["jurisdiction"] == "FSANZ"
        assert len(body["analysis"]["checks"]) == 10
        assert {check["status"] for check in body["analysis"]["checks"]} == {
            "COMPLIANT",
            "NON_COMPLIANT",
            "REVIEW_REQUIRED",
        }
        assert access.recorded == 1
        assert len(persistence.saved) == 1
    finally:
        app.dependency_overrides.clear()


def test_claims_and_ingredients_routes_use_contract_envelope():
    _install_overrides()
    try:
        claims = client.post(
            "/api/compliance/claims",
            json={
                "jurisdiction": "FSANZ",
                "product_name": "Muesli",
                "product_type": "Breakfast cereal",
                "nutrition_info": "Per 100g: Fat 14.1g",
                "claims": ["low_fat", "gluten_free", "good_source_of_protein"],
            },
        )
        ingredients = client.post(
            "/api/compliance/ingredients",
            json={
                "jurisdiction": "FSANZ",
                "ingredient_list": "Oats, almonds, E202",
                "product_name": "Muesli",
                "allergen_declaration": "Contains almonds",
            },
        )
        assert claims.status_code == 200
        assert [c["reason"] for c in claims.json()["analysis"]["checks"]] == [
            "CONTRADICTED",
            "INSUFFICIENT_INPUT",
            "NOT_YET_SUPPORTED",
        ]
        assert ingredients.status_code == 200
        assert ingredients.json()["analysis"]["checks"][0]["reason"] == "NOT_YET_SUPPORTED"
    finally:
        app.dependency_overrides.clear()


def test_chat_response_is_nested_and_supports_unlimited_quota():
    access, persistence = _install_overrides(access=FakeAccessService(unlimited=True))
    ai_service = CapturingAIService()
    app.dependency_overrides[get_compliance_ai_service] = lambda: ai_service
    try:
        response = client.post(
            "/api/chat/ask",
            json={
                "question": "What allergens must be declared?",
                "jurisdiction": "FSANZ",
                "top_k": 9,
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["analysis"]["answer"]
        assert body["analysis"]["citations"]
        assert body["remaining_queries"] is None
        assert ai_service.answer_top_k == 9
        assert access.recorded == 1
        assert persistence.saved == []
    finally:
        app.dependency_overrides.clear()


def test_insufficient_answer_is_free_and_is_not_persisted_in_compliance_table():
    access, persistence = _install_overrides()
    app.dependency_overrides[get_compliance_ai_service] = InsufficientEvidenceService
    try:
        response = client.post(
            "/api/chat/ask",
            json={
                "question": "What rule covers an unsupported topic?",
                "jurisdiction": "FSANZ",
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["analysis"]["insufficient_evidence"] is True
        assert body["remaining_queries"] == 5
        assert access.recorded == 0
        assert persistence.saved == []
    finally:
        app.dependency_overrides.clear()


def test_insufficient_compliance_result_is_persisted_without_using_quota():
    access, persistence = _install_overrides()
    app.dependency_overrides[get_compliance_ai_service] = InsufficientEvidenceService
    try:
        response = client.post(
            "/api/compliance/analyse",
            json={"jurisdiction": "FSANZ", "product_name": "Unknown product"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["analysis"]["insufficient_evidence"] is True
        assert body["remaining_queries"] == 5
        assert access.recorded == 0
        assert len(persistence.saved) == 1
    finally:
        app.dependency_overrides.clear()


def test_image_extraction_is_authenticated_and_does_not_consume_quota():
    access, _ = _install_overrides()
    ai_service = CapturingAIService()
    app.dependency_overrides[get_compliance_ai_service] = lambda: ai_service
    image = Image.new("RGB", (10, 10))
    image_bytes = BytesIO()
    image.save(image_bytes, format="PNG")
    image_bytes.seek(0)
    try:
        response = client.post(
            "/api/labelling/image",
            files={"file": ("label.png", image_bytes, "image/png")},
        )
        assert response.status_code == 200
        assert set(response.json()) == {
            "product_name",
            "business_name_address",
            "ingredient_list",
            "allergen_declaration",
            "nutrition_information",
            "country_of_origin",
            "storage_instructions",
            "net_weight_volume",
            "date_marking",
            "lot_identification",
        }
        assert access.recorded == 0
        assert ai_service.image_bytes.startswith(b"\x89PNG")
        assert ai_service.media_type == "image/png"
    finally:
        app.dependency_overrides.clear()


def test_image_model_failure_follows_structured_contract():
    _install_overrides()
    app.dependency_overrides[get_compliance_ai_service] = BrokenExtractionService
    image = Image.new("RGB", (10, 10))
    image_bytes = BytesIO()
    image.save(image_bytes, format="PNG")
    image_bytes.seek(0)
    try:
        response = client.post(
            "/api/labelling/image",
            files={"file": ("label.png", image_bytes, "image/png")},
        )
        assert response.status_code == 502
        assert response.json()["detail"]["code"] == "MODEL_UNAVAILABLE"
    finally:
        app.dependency_overrides.clear()


def test_quota_and_validation_errors_follow_structured_contract():
    _install_overrides(access=QuotaExceededService())
    try:
        quota = client.post(
            "/api/compliance/analyse",
            json={"product_name": "Muesli"},
        )
        invalid = client.post("/api/chat/ask", json={"question": "x"})
        empty_label = client.post("/api/compliance/analyse", json={})
        assert quota.status_code == 402
        assert quota.json()["detail"]["code"] == "QUOTA_EXCEEDED"
        assert invalid.status_code == 422
        assert invalid.json()["detail"]["code"] == "INVALID_REQUEST"
        assert empty_label.status_code == 422
        assert empty_label.json()["detail"]["code"] == "INVALID_REQUEST"
    finally:
        app.dependency_overrides.clear()


def test_model_and_retrieval_failures_follow_structured_contract():
    _install_overrides()
    try:
        app.dependency_overrides[get_compliance_ai_service] = lambda: BrokenFixtureService(
            IntegrationModelUnavailableError("Model call failed.")
        )
        model = client.post(
            "/api/compliance/analyse",
            json={"product_name": "Muesli"},
        )
        assert model.status_code == 502
        assert model.json()["detail"]["code"] == "MODEL_UNAVAILABLE"

        app.dependency_overrides[get_compliance_ai_service] = lambda: BrokenFixtureService(
            IntegrationRetrievalUnavailableError("Index unavailable.")
        )
        retrieval = client.post(
            "/api/compliance/analyse",
            json={"product_name": "Muesli"},
        )
        assert retrieval.status_code == 503
        assert retrieval.json()["detail"]["code"] == "RETRIEVAL_UNAVAILABLE"
    finally:
        app.dependency_overrides.clear()
