"""
AiComplianceService: the real pipeline behind the five ComplianceAiService
methods. Converts the checkers' internal dataclasses into the Pydantic types
declared in app.schemas.integration at this boundary, and nowhere else.
"""
from __future__ import annotations

import logging

from app.schemas.integration import (
    LABEL_FIELDS,
    AnswerResult,
    ClaimsCheckRequest,
    ComplianceCheck,
    ComplianceResult,
    ExtractLabelResponse,
    IngredientsCheckRequest,
    LabelCheckRequest,
)

from app.services.integration_errors import IntegrationRetrievalUnavailableError

from . import answer as answer_module
from . import claims_check as claims_module
from . import extract_label as extract_label_module
from . import ingredient_check as ingredient_module
from . import label_check as label_module
from .bedrock import Completion
from .llm import LLM, BedrockLLM
from .query_planning import plan_queries
from .retriever import PineconeRetriever
from .vision import BedrockVision, Vision

logger = logging.getLogger(__name__)


class _LazyBedrockLLM:
    """Defers constructing the real BedrockLLM until complete() is actually
    called. Some checker paths (no ingredients submitted, nothing retrieved)
    decide everything in code and never call the model at all, and those
    paths must not require Bedrock configuration to run."""

    def __init__(self) -> None:
        self._llm: LLM | None = None

    def complete(self, prompt: str) -> Completion:
        if self._llm is None:
            self._llm = BedrockLLM()
        return self._llm.complete(prompt)


def _label_fields(request: LabelCheckRequest) -> dict[str, str]:
    """`request.fields()` if the schema carries that helper, otherwise built
    from the ten declared label field names directly. The schema is the
    backend developer's; this works whichever way it is shaped."""
    fields_method = getattr(request, "fields", None)
    if callable(fields_method):
        return fields_method()
    return {key: getattr(request, key) for key in LABEL_FIELDS}


def _to_compliance_result(result) -> ComplianceResult:
    checks = [
        ComplianceCheck(
            item=c.item,
            status=c.status,
            reason=c.reason,
            message=c.message,
            recommendation=c.recommendation,
            citations=c.citations,
        )
        for c in result.checks
    ]
    # insufficient_evidence means nothing in the response was grounded: it is
    # true only when there is at least one check and every one of them came
    # back REVIEW_REQUIRED with reason NO_EVIDENCE_RETRIEVED. A mixed result
    # - some checks actually decided (SATISFIED, CONTRADICTED, or any other
    # REVIEW_REQUIRED reason), others with no evidence - is not "insufficient
    # evidence" overall, just partially reviewed, so this must be false.
    insufficient_evidence = bool(checks) and all(
        c.status == "REVIEW_REQUIRED" and c.reason == "NO_EVIDENCE_RETRIEVED" for c in checks
    )
    return ComplianceResult(
        status=result.overall_status,
        summary=result.summary,
        insufficient_evidence=insufficient_evidence,
        checks=checks,
    )


class AiComplianceService:
    """Synchronous. extract_label runs in the backend's thread pool, so
    nothing here may be a coroutine.

    Constructor injection with lazy defaults: a test hands in fakes for
    retriever/llm/vision and nothing here ever touches AWS or Pinecone. The
    real ones are built on first use, not in __init__, so constructing this
    class (which happens once per process, cached by the route's dependency)
    never fails just because credentials are not configured yet.
    """

    def __init__(self, retriever=None, llm: LLM | None = None, vision: Vision | None = None) -> None:
        self._retriever = retriever
        self._llm = llm
        self._vision = vision

    def _get_retriever(self):
        if self._retriever is None:
            from app.services.semantic_retrieval import (
                SemanticRetrievalError,
                SemanticRetrievalService,
            )
            try:
                self._retriever = PineconeRetriever(SemanticRetrievalService())
            except SemanticRetrievalError as exc:
                # SemanticRetrievalService's constructor raises this itself
                # (e.g. missing Pinecone configuration), before
                # PineconeRetriever.search ever gets a chance to translate
                # it, so it must be caught here too.
                raise IntegrationRetrievalUnavailableError(str(exc)) from exc
        return self._retriever

    def _get_llm(self) -> LLM:
        if self._llm is None:
            self._llm = _LazyBedrockLLM()
        return self._llm

    def _get_vision(self) -> Vision:
        if self._vision is None:
            self._vision = BedrockVision()
        return self._vision

    def check_label(self, request: LabelCheckRequest) -> ComplianceResult:
        result = label_module.check_label(
            _label_fields(request),
            self._get_retriever(),
            self._get_llm(),
            request.jurisdiction,
            k=request.top_k,
        )
        return _to_compliance_result(result)

    def check_claims(self, request: ClaimsCheckRequest) -> ComplianceResult:
        result = claims_module.check_claims(
            request.product_name,
            request.product_type,
            request.nutrition_info,
            request.claims,
            self._get_retriever(),
            self._get_llm(),
            request.jurisdiction,
        )
        return _to_compliance_result(result)

    def check_ingredients(self, request: IngredientsCheckRequest) -> ComplianceResult:
        result = ingredient_module.check_ingredients(
            request.ingredient_list,
            self._get_retriever(),
            self._get_llm(),
            request.jurisdiction,
            product_name=request.product_name,
            allergen_declaration=request.allergen_declaration,
        )
        return _to_compliance_result(result)

    def answer(self, question: str, jurisdiction: str, top_k: int) -> AnswerResult:
        llm = self._get_llm()
        retriever = self._get_retriever()
        queries = plan_queries(question, llm)
        search_many = getattr(retriever, "search_many", None)
        if callable(search_many):
            hits = search_many(queries, jurisdiction=jurisdiction, k=top_k)
        else:
            # Existing injected retrievers remain valid for contract tests and
            # alternative implementations that only expose search().
            hits = retriever.search(question, jurisdiction=jurisdiction, k=top_k)
        result = answer_module.generate(question, hits, llm, jurisdiction)
        return AnswerResult(
            answer=result.answer,
            citations=result.citations,
            insufficient_evidence=result.insufficient_evidence,
        )

    def extract_label(self, image_bytes: bytes, media_type: str) -> ExtractLabelResponse:
        result = extract_label_module.extract_label(image_bytes, media_type, self._get_vision())
        # Model and token usage is cost data, not user-facing: it is logged
        # here for the production backend to persist, and never returned on
        # the wire.
        logger.info(
            "label extraction: model=%s input_tokens=%d output_tokens=%d elapsed_seconds=%.3f",
            result.model,
            result.input_tokens,
            result.output_tokens,
            result.elapsed_seconds,
        )
        return ExtractLabelResponse(**result.fields)
