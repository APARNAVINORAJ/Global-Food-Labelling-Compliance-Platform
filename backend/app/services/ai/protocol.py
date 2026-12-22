"""
The interface backend routes call. Defined here so both AiComplianceService
and any fake used in a route test can be checked against the same contract;
the signatures are the backend developer's and must not change.
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable

from app.schemas.integration import (
    AnswerResult,
    ClaimsCheckRequest,
    ComplianceResult,
    ExtractLabelResponse,
    IngredientsCheckRequest,
    LabelCheckRequest,
)


@runtime_checkable
class ComplianceAiService(Protocol):
    def check_label(self, request: LabelCheckRequest) -> ComplianceResult: ...
    def check_claims(self, request: ClaimsCheckRequest) -> ComplianceResult: ...
    def check_ingredients(self, request: IngredientsCheckRequest) -> ComplianceResult: ...
    def answer(self, question: str, jurisdiction: str, top_k: int) -> AnswerResult: ...
    def extract_label(self, image_bytes: bytes, media_type: str) -> ExtractLabelResponse: ...
