from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


LABEL_FIELDS = (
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
)


ComplianceStatus = Literal[
    "COMPLIANT",
    "NON_COMPLIANT",
    "REVIEW_REQUIRED",
]

CheckReason = Literal[
    "SATISFIED",
    "NOT_PROVIDED",
    "CONTRADICTED",
    "NO_EVIDENCE_RETRIEVED",
    "INSUFFICIENT_INPUT",
    "NOT_YET_SUPPORTED",
]


class Citation(BaseModel):
    jurisdiction: str
    standard: str
    clause: str | None = None
    section_title: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    document_version: str | None = None
    relevance_score: float | None = None


class ComplianceCheck(BaseModel):
    item: str
    status: ComplianceStatus
    reason: CheckReason
    message: str
    recommendation: str | None = None
    citations: list[Citation] = Field(default_factory=list)


class ComplianceResult(BaseModel):
    status: ComplianceStatus
    summary: str
    insufficient_evidence: bool = False
    checks: list[ComplianceCheck] = Field(default_factory=list)


class ComplianceResponse(BaseModel):
    record_id: UUID
    jurisdiction: str
    analysis: ComplianceResult
    plan: str
    remaining_queries: int | None = None


class LabelCheckRequest(BaseModel):
    jurisdiction: str = "FSANZ"
    top_k: int = Field(default=3, ge=1, le=15)
    product_name: str = ""
    business_name_address: str = ""
    ingredient_list: str = ""
    allergen_declaration: str = ""
    nutrition_information: str = ""
    country_of_origin: str = ""
    storage_instructions: str = ""
    net_weight_volume: str = ""
    date_marking: str = ""
    lot_identification: str = ""

    @model_validator(mode="after")
    def at_least_one_field(self):
        if not any(getattr(self, field).strip() for field in LABEL_FIELDS):
            raise ValueError("At least one label field must be provided.")
        return self


class ClaimsCheckRequest(BaseModel):
    jurisdiction: str = "FSANZ"
    product_name: str = ""
    product_type: str = ""
    nutrition_info: str = ""
    claims: list[str] = Field(default_factory=list)


class IngredientsCheckRequest(BaseModel):
    jurisdiction: str = "FSANZ"
    ingredient_list: str = ""
    product_name: str = ""
    allergen_declaration: str = ""


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    jurisdiction: str = "FSANZ"
    top_k: int = Field(default=5, ge=1, le=15)


class AnswerResult(BaseModel):
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    insufficient_evidence: bool = False


class AnswerResponse(BaseModel):
    record_id: UUID
    jurisdiction: str
    analysis: AnswerResult
    plan: str
    remaining_queries: int | None = None


class ExtractLabelResponse(BaseModel):
    product_name: str
    business_name_address: str
    ingredient_list: str
    allergen_declaration: str
    nutrition_information: str
    country_of_origin: str
    storage_instructions: str
    net_weight_volume: str
    date_marking: str
    lot_identification: str
