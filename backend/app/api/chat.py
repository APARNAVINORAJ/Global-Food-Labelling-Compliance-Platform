from uuid import uuid4

from fastapi import APIRouter, Depends, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.compliance import (
    _error,
    get_access_service,
    get_compliance_ai_service,
)
from app.auth.dependencies import get_current_user
from app.models.database import get_db
from app.models.user import User
from app.schemas.integration import AnswerResponse, AskRequest
from app.services.access_control import (
    AccessControlError,
    UsageLimitExceededError,
    UserAccessService,
)
from app.services.ai.protocol import ComplianceAiService
from app.services.integration_errors import (
    IntegrationModelUnavailableError,
    IntegrationRetrievalUnavailableError,
)


router = APIRouter(prefix="/chat", tags=["Chat"])


@router.get("")
def chat_status():
    return {"status": "ready", "module": "chat"}


@router.post("/ask", response_model=AnswerResponse)
def ask_question(
    request: AskRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    access_service: UserAccessService = Depends(get_access_service),
    ai_service: ComplianceAiService = Depends(get_compliance_ai_service),
):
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
        answer = ai_service.answer(
            request.question,
            request.jurisdiction,
            request.top_k,
        )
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
        usage = (
            access
            if answer.insufficient_evidence
            else access_service.record_successful_query(
                db=db,
                user_id=current_user.id,
            )
        )
    except (AccessControlError, SQLAlchemyError) as exc:
        raise _error(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "DATABASE_UNAVAILABLE",
            "Unable to record the completed answer.",
        ) from exc

    return AnswerResponse(
        record_id=uuid4(),
        jurisdiction=request.jurisdiction,
        analysis=answer,
        plan=usage["plan"],
        remaining_queries=usage["remaining_queries"],
    )
