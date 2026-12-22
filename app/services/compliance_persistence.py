import json
from typing import Any

from sqlalchemy.orm import Session

from app.models.compliance_record import ComplianceRecord
from app.schemas.compliance_analysis import ComplianceAnalysisResult


class CompliancePersistenceError(Exception):
    """Raised when compliance results cannot be persisted."""


class CompliancePersistenceService:
    """Stores completed compliance analyses."""

    def save_result(
        self,
        db: Session,
        user_id: str,
        country_code: str,
        label_text: str,
        result: ComplianceAnalysisResult,
    ) -> ComplianceRecord:
        try:
            record = ComplianceRecord(
                user_id=user_id,
                country_code=country_code.upper(),
                label_text=label_text.strip(),
                compliance_status=result.status,
                summary=result.summary,
                issues_json=json.dumps(
                    [
                        issue.model_dump()
                        for issue in result.issues
                    ]
                ),
                sources_json=json.dumps(
                    [
                        source.model_dump()
                        for source in result.sources
                    ]
                ),
            )

            db.add(record)
            db.commit()
            db.refresh(record)

            return record

        except Exception as exc:
            db.rollback()

            raise CompliancePersistenceError(
                "Unable to save compliance analysis."
            ) from exc

    def save_contract_result(
        self,
        db: Session,
        user_id: str,
        jurisdiction: str,
        request_payload: dict[str, Any],
        status: str,
        summary: str,
        checks: list[dict[str, Any]],
    ) -> ComplianceRecord:
        """Persist an integration-contract result in the existing record table."""
        try:
            citations = [
                citation
                for check in checks
                for citation in check.get("citations", [])
            ]
            record = ComplianceRecord(
                user_id=user_id,
                country_code=jurisdiction.upper(),
                label_text=json.dumps(request_payload),
                compliance_status=status,
                summary=summary,
                issues_json=json.dumps(checks),
                sources_json=json.dumps(citations),
            )
            db.add(record)
            db.commit()
            db.refresh(record)
            return record
        except Exception as exc:
            db.rollback()
            raise CompliancePersistenceError(
                "Unable to save integration result."
            ) from exc
