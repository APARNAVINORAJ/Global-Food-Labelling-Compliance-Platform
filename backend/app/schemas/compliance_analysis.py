from typing import Literal

from pydantic import BaseModel, Field


ComplianceStatus = Literal[
    "COMPLIANT",
    "NON_COMPLIANT",
    "REVIEW_REQUIRED",
]

IssueSeverity = Literal[
    "low",
    "medium",
    "high",
]


class ComplianceIssue(BaseModel):
    field: str | None = None
    issue: str
    severity: IssueSeverity
    regulation: str | None = None
    recommendation: str | None = None


class ComplianceSource(BaseModel):
    document_name: str
    document_type: str | None = None
    source_key: str | None = None
    chunk_index: int | None = None
    relevance_score: float | None = None


class ComplianceAnalysisResult(BaseModel):
    status: ComplianceStatus
    summary: str
    issues: list[ComplianceIssue] = Field(default_factory=list)
    sources: list[ComplianceSource] = Field(default_factory=list)