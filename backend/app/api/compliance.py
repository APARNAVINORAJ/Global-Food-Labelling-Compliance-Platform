from collections.abc import Callable
from functools import lru_cache
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.models.database import get_db
from app.models.user import User
from app.schemas.integration import (
    ClaimsCheckRequest,
    ComplianceResponse,
    ComplianceResult,
    IngredientsCheckRequest,
    LabelCheckRequest,
)
from app.services.access_control import (
    AccessControlError,
    UsageLimitExceededError,
    UserAccessService,
)
from app.services.compliance_persistence import (
    CompliancePersistenceError,
    CompliancePersistenceService,
)
from app.services.integration_errors import (
    IntegrationModelUnavailableError,
    IntegrationRetrievalUnavailableError,
)
from app.services.ai.protocol import ComplianceAiService
from app.services.ai.service import AiComplianceService


router = APIRouter(prefix="/compliance", tags=["Compliance"])


def get_access_service() -> UserAccessService:
    return UserAccessService()


def get_persistence_service() -> CompliancePersistenceService:
    return CompliancePersistenceService()


@lru_cache
def get_compliance_ai_service() -> ComplianceAiService:
    return AiComplianceService()


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"code": code, "message": message},
    )


def _run_check(
    *,
    request: Any,
    jurisdiction: str,
    analyse: Callable[[], ComplianceResult],
    db: Session,
    current_user: User,
    access_service: UserAccessService,
    persistence_service: CompliancePersistenceService,
) -> ComplianceResponse:
    try:
        access = access_service.check_access(db=db, user_id=current_user.id)
    except UsageLimitExceededError as exc:
        raise _error(
            status.HTTP_402_PAYMENT_REQUIRED,
            "QUOTA_EXCEEDED",
            str(exc),
        ) from exc
    except (AccessControlError, SQLAlchemyError) as exc:
        raise _error(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "DATABASE_UNAVAILABLE",
            "Unable to verify user access.",
        ) from exc

    try:
        result = analyse()
    except IntegrationModelUnavailableError as exc:
        raise _error(
            status.HTTP_502_BAD_GATEWAY,
            "MODEL_UNAVAILABLE",
            str(exc),
        ) from exc
    except IntegrationRetrievalUnavailableError as exc:
        raise _error(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "RETRIEVAL_UNAVAILABLE",
            str(exc),
        ) from exc
    try:
        record = persistence_service.save_contract_result(
            db=db,
            user_id=current_user.id,
            jurisdiction=jurisdiction,
            request_payload=request.model_dump(),
            status=result.status,
            summary=result.summary,
            checks=[check.model_dump() for check in result.checks],
        )
        usage = (
            access
            if result.insufficient_evidence
            else access_service.record_successful_query(
                db=db,
                user_id=current_user.id,
            )
        )
    except (CompliancePersistenceError, AccessControlError, SQLAlchemyError) as exc:
        raise _error(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "DATABASE_UNAVAILABLE",
            "Unable to save the completed analysis.",
        ) from exc

    return ComplianceResponse(
        record_id=record.id,
        jurisdiction=jurisdiction,
        analysis=result,
        plan=usage["plan"],
        remaining_queries=usage["remaining_queries"],
    )


@router.get("")
def compliance_status():
    return {"status": "ready", "module": "compliance"}


@router.get("/me")
def authenticated_user(current_user: User = Depends(get_current_user)):
    return {
        "id": current_user.id,
        "email": current_user.email,
        "role": current_user.role,
        "cognito_sub": current_user.cognito_sub,
    }


@router.post("/analyse", response_model=ComplianceResponse)
def analyse_compliance(
    request: LabelCheckRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    access_service: UserAccessService = Depends(get_access_service),
    ai_service: ComplianceAiService = Depends(get_compliance_ai_service),
    persistence_service: CompliancePersistenceService = Depends(get_persistence_service),
):
    return _run_check(
        request=request,
        jurisdiction=request.jurisdiction,
        analyse=lambda: ai_service.check_label(request),
        db=db,
        current_user=current_user,
        access_service=access_service,
        persistence_service=persistence_service,
    )


@router.post("/claims", response_model=ComplianceResponse)
def analyse_claims(
    request: ClaimsCheckRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    access_service: UserAccessService = Depends(get_access_service),
    ai_service: ComplianceAiService = Depends(get_compliance_ai_service),
    persistence_service: CompliancePersistenceService = Depends(get_persistence_service),
):
    return _run_check(
        request=request,
        jurisdiction=request.jurisdiction,
        analyse=lambda: ai_service.check_claims(request),
        db=db,
        current_user=current_user,
        access_service=access_service,
        persistence_service=persistence_service,
    )


@router.post("/ingredients", response_model=ComplianceResponse)
def analyse_ingredients(
    request: IngredientsCheckRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    access_service: UserAccessService = Depends(get_access_service),
    ai_service: ComplianceAiService = Depends(get_compliance_ai_service),
    persistence_service: CompliancePersistenceService = Depends(get_persistence_service),
):
    return _run_check(
        request=request,
        jurisdiction=request.jurisdiction,
        analyse=lambda: ai_service.check_ingredients(request),
        db=db,
        current_user=current_user,
        access_service=access_service,
        persistence_service=persistence_service,
    )
