"""Tests for AiComplianceService: satisfies the Protocol, is synchronous,
never touches AWS or Pinecone when given fakes, and returns the Pydantic
types declared in app.schemas.integration."""
from dataclasses import dataclass

import pytest

from app.schemas.integration import (
    ClaimsCheckRequest,
    ComplianceResponse,
    ComplianceResult,
    ExtractLabelResponse,
    IngredientsCheckRequest,
    LabelCheckRequest,
)
from app.services.ai.bedrock import Completion
from app.services.ai.claims_check import CLAIM_QUERIES
from app.services.ai.protocol import ComplianceAiService
from app.services.ai.service import AiComplianceService
from app.services.ai.types import Hit, RetrievedChunk
from app.services.integration_errors import IntegrationRetrievalUnavailableError


def make_hits(n: int = 2) -> list[Hit]:
    return [
        Hit(
            chunk=RetrievedChunk(
                text=f"Excerpt {i}.",
                jurisdiction="FSANZ",
                container=f"Standard {i}.0.0",
                section=f"{i}.0.0-1",
                page_start=i,
                page_end=i,
            ),
            score=0.9,
        )
        for i in range(1, n + 1)
    ]


class FakeRetriever:
    def __init__(self, hits):
        self._hits = hits

    def search(self, question, jurisdiction="FSANZ", k=5):
        return self._hits


class MultiQueryRetriever(FakeRetriever):
    def __init__(self, hits):
        super().__init__(hits)
        self.queries = None

    def search_many(self, queries, jurisdiction="FSANZ", k=5):
        self.queries = queries
        return self._hits


class SelectiveRetriever:
    """Returns `hits` for any query except one of `empty_queries`, which
    comes back empty instead."""

    def __init__(self, hits, empty_queries):
        self._hits = hits
        self._empty_queries = empty_queries

    def search(self, question, jurisdiction="FSANZ", k=5):
        if question in self._empty_queries:
            return []
        return self._hits


@dataclass
class FakeLLM:
    reply_text: str

    def complete(self, prompt: str) -> Completion:
        return Completion(text=self.reply_text, input_tokens=1, output_tokens=1, model="fake-model")


@dataclass
class FakeVision:
    reply_text: str

    def read_image(self, image_bytes, media_type, prompt, max_tokens=600) -> Completion:
        return Completion(text=self.reply_text, input_tokens=1, output_tokens=1, model="fake-vision")


def test_ai_compliance_service_satisfies_protocol():
    service: ComplianceAiService = AiComplianceService()
    assert isinstance(service, ComplianceAiService)


def test_construction_touches_nothing_without_use():
    """Building the service must never reach for AWS or Pinecone: only
    calling a method should, and only for what that method actually needs."""
    AiComplianceService()  # no credentials in this test environment; must not raise


def test_check_label_returns_compliance_result():
    all_compliant = "\n\n".join(
        f"FIELD: {key}\nSTATUS: COMPLIANT\nMESSAGE: ok\nRECOMMENDATION: none\nUSED: 1"
        for key in [
            "product_name", "business_name_address", "ingredient_list",
            "allergen_declaration", "nutrition_information", "country_of_origin",
            "storage_instructions", "net_weight_volume", "date_marking",
            "lot_identification",
        ]
    )
    service = AiComplianceService(retriever=FakeRetriever(make_hits()), llm=FakeLLM(all_compliant))
    request = LabelCheckRequest(
        product_name="Muesli Bar",
        business_name_address="Sunrise Bakery, Auckland",
        ingredient_list="Rolled oats, honey",
        allergen_declaration="Contains oats.",
        nutrition_information="Per 100g: Energy 1850kJ",
        country_of_origin="Made in New Zealand",
        storage_instructions="Store in a cool, dry place.",
        net_weight_volume="180g",
        date_marking="Best Before 12 03 2027",
        lot_identification="LOT 24A118",
    )

    result = service.check_label(request)

    assert isinstance(result, ComplianceResult)
    assert result.status == "COMPLIANT"
    assert len(result.checks) == 10

    # Also confirm the full envelope this feeds into constructs cleanly.
    response = ComplianceResponse(
        record_id="8f1c2b7e-4f3a-4c21-9a6e-2b1d7e9c0a33",
        jurisdiction=request.jurisdiction,
        analysis=result,
        plan="FREE",
        remaining_queries=4,
    )
    assert response.analysis is result


def test_check_claims_returns_compliance_result():
    service = AiComplianceService(retriever=FakeRetriever([]))
    request = ClaimsCheckRequest(claims=["reduced_fat"])

    result = service.check_claims(request)

    assert isinstance(result, ComplianceResult)
    assert result.checks[0].reason == "INSUFFICIENT_INPUT"


def test_check_ingredients_returns_compliance_result():
    service = AiComplianceService(retriever=FakeRetriever([]))
    request = IngredientsCheckRequest(ingredient_list="")

    result = service.check_ingredients(request)

    assert isinstance(result, ComplianceResult)
    assert result.checks[0].reason == "NOT_PROVIDED"


def test_answer_returns_answer_result_with_only_the_three_fields():
    service = AiComplianceService(
        retriever=FakeRetriever(make_hits()),
        llm=FakeLLM("An answer.\nUSED: 1"),
    )

    result = service.answer("Can I add potassium sorbate?", "FSANZ", top_k=3)

    assert result.answer == "An answer."
    assert len(result.citations) == 1
    assert result.insufficient_evidence is False
    assert set(result.model_dump().keys()) == {"answer", "citations", "insufficient_evidence"}


def test_answer_uses_planned_queries_when_retriever_supports_them():
    class SequencedLLM:
        def __init__(self):
            self.replies = iter([
                '["applicable definitions", "referenced tables and exceptions"]',
                "An answer.\nUSED: 1",
            ])

        def complete(self, prompt):
            return Completion(
                text=next(self.replies),
                input_tokens=1,
                output_tokens=1,
                model="fake-model",
            )

    retriever = MultiQueryRetriever(make_hits())
    service = AiComplianceService(retriever=retriever, llm=SequencedLLM())

    result = service.answer("What rules apply?", "FSANZ", top_k=3)

    assert result.answer == "An answer."
    assert retriever.queries == [
        "What rules apply?",
        "applicable definitions",
        "referenced tables and exceptions",
    ]


def test_extract_label_returns_only_the_ten_fields():
    reply = "product_name: Rolled Oats\nnet_weight_volume: 750g"
    service = AiComplianceService(vision=FakeVision(reply))

    result = service.extract_label(b"fake-bytes", "image/jpeg")

    assert isinstance(result, ExtractLabelResponse)
    assert result.product_name == "Rolled Oats"
    assert result.net_weight_volume == "750g"
    assert not hasattr(result, "model")
    assert not hasattr(result, "input_tokens")


# ---------- insufficient_evidence: only true when nothing was grounded ----------

def test_mixed_result_is_not_insufficient_evidence():
    """A result with some checks actually decided and others lacking
    evidence is not "insufficient evidence" overall - that flag means
    nothing in the response was grounded, and here something was. This is
    the exact case the previous `any(...)` implementation got wrong: it
    would have set this true off the one NO_EVIDENCE_RETRIEVED check alone.
    """
    reply = "CLAIM: low_fat\nSTATUS: COMPLIANT\nMESSAGE: ok\nRECOMMENDATION: none\nUSED: 1"
    retriever = SelectiveRetriever(
        make_hits(), empty_queries={CLAIM_QUERIES["good_source_of_protein"]}
    )
    service = AiComplianceService(retriever=retriever, llm=FakeLLM(reply))
    request = ClaimsCheckRequest(
        nutrition_info="Per 100g: Fat 1g, Protein 6g",
        claims=["low_fat", "good_source_of_protein"],
    )

    result = service.check_claims(request)

    statuses = {c.item: (c.status, c.reason) for c in result.checks}
    assert statuses["Low fat"] == ("COMPLIANT", "SATISFIED")
    assert statuses["Good source of protein"] == ("REVIEW_REQUIRED", "NO_EVIDENCE_RETRIEVED")
    assert result.insufficient_evidence is False


def test_all_checks_lacking_evidence_is_insufficient_evidence():
    """The true case: every check came back REVIEW_REQUIRED / NO_EVIDENCE_RETRIEVED,
    so nothing in the response was actually grounded."""
    service = AiComplianceService(retriever=FakeRetriever([]))
    request = ClaimsCheckRequest(
        nutrition_info="Per 100g: Protein 6g",
        claims=["good_source_of_protein"],
    )

    result = service.check_claims(request)

    assert result.checks[0].status == "REVIEW_REQUIRED"
    assert result.checks[0].reason == "NO_EVIDENCE_RETRIEVED"
    assert result.insufficient_evidence is True


def test_no_checks_is_not_insufficient_evidence():
    """No claims submitted means no checks at all, which is not the same as
    every check lacking evidence."""
    service = AiComplianceService(retriever=FakeRetriever([]))
    request = ClaimsCheckRequest(claims=[])

    result = service.check_claims(request)

    assert result.checks == []
    assert result.insufficient_evidence is False


# ---------- retriever construction errors are translated ----------

def test_failing_retriever_construction_raises_integration_error(monkeypatch):
    """SemanticRetrievalService's constructor itself can raise
    SemanticRetrievalError (e.g. missing Pinecone configuration), before
    PineconeRetriever.search ever gets a chance to translate anything, so
    _get_retriever must catch it there too, not just at search time."""
    from app.services.semantic_retrieval import SemanticRetrievalError

    class FailingSemanticRetrievalService:
        def __init__(self, *args, **kwargs):
            raise SemanticRetrievalError("Pinecone API key is not configured.")

    monkeypatch.setattr(
        "app.services.semantic_retrieval.SemanticRetrievalService",
        FailingSemanticRetrievalService,
    )

    service = AiComplianceService()

    with pytest.raises(IntegrationRetrievalUnavailableError):
        service.answer("A question?", "FSANZ", top_k=3)
