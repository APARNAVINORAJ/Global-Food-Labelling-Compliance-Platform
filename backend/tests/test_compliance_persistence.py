from app.schemas.compliance_analysis import (
    ComplianceAnalysisResult,
    ComplianceIssue,
    ComplianceSource,
)
from app.services.compliance_persistence import (
    CompliancePersistenceService,
)


class FakeDB:
    def __init__(self):
        self.added = None
        self.committed = False
        self.refreshed = False
        self.rolled_back = False

    def add(self, value):
        self.added = value

    def commit(self):
        self.committed = True

    def refresh(self, value):
        self.refreshed = True

        if value.id is None:
            value.id = "record-123"

    def rollback(self):
        self.rolled_back = True


def test_save_compliance_result():
    result = ComplianceAnalysisResult(
        status="NON_COMPLIANT",
        summary="Allergen declaration requires correction.",
        issues=[
            ComplianceIssue(
                field="allergens",
                issue="Allergen declaration is unclear.",
                severity="high",
                regulation="Allergens must be clearly declared.",
                recommendation="Add a clear allergen declaration.",
            )
        ],
        sources=[
            ComplianceSource(
                document_name="food-standard.pdf",
                document_type="standards",
                source_key=(
                    "regulations/australia/"
                    "standards/food-standard.pdf"
                ),
                chunk_index=1,
                relevance_score=0.95,
            )
        ],
    )

    db = FakeDB()

    service = CompliancePersistenceService()

    record = service.save_result(
        db=db,
        user_id="user-1",
        country_code="au",
        label_text="Contains milk.",
        result=result,
    )

    assert record.user_id == "user-1"
    assert record.country_code == "AU"
    assert record.compliance_status == "NON_COMPLIANT"
    assert record.summary == (
        "Allergen declaration requires correction."
    )

    assert db.committed is True
    assert db.refreshed is True

    assert record.get_issues()[0]["field"] == "allergens"
    assert (
        record.get_sources()[0]["document_name"]
        == "food-standard.pdf"
    )