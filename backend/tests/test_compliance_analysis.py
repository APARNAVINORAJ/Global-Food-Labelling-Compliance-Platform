import pytest

from app.services.compliance_analysis import (
    ComplianceAnalysisError,
    ComplianceAnalysisResponseError,
    ComplianceAnalysisService,
)


class FakeRetrievalService:
    def search(
        self,
        query,
        jurisdiction,
        top_k=5,
    ):
        return [
            {
                "id": "chunk-1",
                "score": 0.96,
                "text": (
                    "Food labels must clearly declare "
                    "relevant allergen information."
                ),
                "country_code": "AU",
                "document_name": "food-standard.pdf",
                "document_type": "standards",
                "source_key": (
                    "regulations/australia/"
                    "standards/food-standard.pdf"
                ),
                "chunk_index": 2,
            }
        ]


class FakeAIService:
    def invoke_model(
        self,
        prompt,
        system_prompt=None,
    ):
        return """
        {
          "status": "NON_COMPLIANT",
          "summary": "The label has an allergen declaration issue.",
          "issues": [
            {
              "field": "allergens",
              "issue": "Allergen information is unclear.",
              "severity": "high",
              "regulation": "Allergens must be clearly declared.",
              "recommendation": "Add a clear allergen declaration."
            }
          ]
        }
        """


class InvalidJSONAIService:
    def invoke_model(
        self,
        prompt,
        system_prompt=None,
    ):
        return "This is not JSON."


class EmptyRetrievalService:
    def search(
        self,
        query,
        jurisdiction,
        top_k=5,
    ):
        return []


def test_successful_compliance_analysis():
    service = ComplianceAnalysisService(
        ai_service=FakeAIService(),
        retrieval_service=FakeRetrievalService(),
    )

    result = service.analyse(
        label_text=(
            "Chocolate biscuit. "
            "Contains milk and may contain peanuts."
        ),
        country_code="AU",
    )

    assert result.status == "NON_COMPLIANT"
    assert len(result.issues) == 1
    assert result.issues[0].field == "allergens"
    assert result.issues[0].severity == "high"

    assert len(result.sources) == 1
    assert (
        result.sources[0].document_name
        == "food-standard.pdf"
    )
    assert result.sources[0].relevance_score == 0.96


def test_empty_label_raises_error():
    service = ComplianceAnalysisService(
        ai_service=FakeAIService(),
        retrieval_service=FakeRetrievalService(),
    )

    with pytest.raises(ComplianceAnalysisError):
        service.analyse(
            label_text="",
            country_code="AU",
        )


def test_no_regulations_found():
    service = ComplianceAnalysisService(
        ai_service=FakeAIService(),
        retrieval_service=EmptyRetrievalService(),
    )

    with pytest.raises(
        ComplianceAnalysisError,
        match="No relevant regulatory information",
    ):
        service.analyse(
            label_text="Example label",
            country_code="AU",
        )


def test_invalid_ai_json_response():
    service = ComplianceAnalysisService(
        ai_service=InvalidJSONAIService(),
        retrieval_service=FakeRetrievalService(),
    )

    with pytest.raises(
        ComplianceAnalysisResponseError
    ):
        service.analyse(
            label_text="Example label",
            country_code="AU",
        )


def test_markdown_json_response_is_supported():
    class MarkdownAIService:
        def invoke_model(
            self,
            prompt,
            system_prompt=None,
        ):
            return """```json
{
  "status": "COMPLIANT",
  "summary": "No issues identified.",
  "issues": []
}
```"""

    service = ComplianceAnalysisService(
        ai_service=MarkdownAIService(),
        retrieval_service=FakeRetrievalService(),
    )

    result = service.analyse(
        label_text="Example compliant label",
        country_code="AU",
    )

    assert result.status == "COMPLIANT"
    assert result.issues == []


def test_services_are_required():
    service = ComplianceAnalysisService()

    with pytest.raises(ComplianceAnalysisError):
        service.analyse(
            label_text="Example label",
            country_code="AU",
        )
