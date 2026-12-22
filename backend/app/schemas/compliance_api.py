from pydantic import BaseModel, Field

from app.schemas.compliance_analysis import (
    ComplianceAnalysisResult,
)


class ComplianceAnalysisRequest(BaseModel):
    label_text: str = Field(min_length=1)
    country_code: str = "AU"
    top_k: int = Field(default=5, ge=1, le=20)


class ComplianceAnalysisResponse(BaseModel):
    record_id: str
    analysis: ComplianceAnalysisResult
    plan: str
    remaining_queries: int | None
