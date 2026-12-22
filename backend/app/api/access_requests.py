import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_admin_user
from app.models.access_request import AccessRequest, AccessRequestStatus
from app.models.database import get_db
from app.models.user import User
from app.services.cognito_provisioning import (
    CognitoProvisioningError,
    CognitoProvisioningService,
)


router = APIRouter(prefix="/access-requests", tags=["Access Requests"])

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_SUBMISSION_MESSAGE = (
    "Your access request has been received. An administrator will contact "
    "you if access is approved."
)


class AccessRequestCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    work_email: str = Field(min_length=3, max_length=255)
    company: str = Field(min_length=1, max_length=200)

    @field_validator("full_name", "company", mode="before")
    @classmethod
    def strip_required_text(cls, value):
        if isinstance(value, str):
            value = value.strip()
        if not value:
            raise ValueError("Field must not be blank.")
        return value

    @field_validator("work_email", mode="before")
    @classmethod
    def normalize_email(cls, value):
        if not isinstance(value, str):
            raise ValueError("A valid work email is required.")
        value = value.strip().lower()
        if not _EMAIL_PATTERN.fullmatch(value):
            raise ValueError("A valid work email is required.")
        return value


class AccessRequestSubmissionResponse(BaseModel):
    message: str


class AccessRequestResponse(BaseModel):
    id: str
    full_name: str
    work_email: str
    company: str
    status: str
    reviewed_by_user_id: str | None
    cognito_username: str | None
    failure_reason: str | None
    created_at: datetime
    reviewed_at: datetime | None
    provisioned_at: datetime | None
    updated_at: datetime


class RejectAccessRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("reason", mode="before")
    @classmethod
    def strip_reason(cls, value):
        if isinstance(value, str):
            value = value.strip()
        if not value:
            raise ValueError("A rejection reason is required.")
        return value


def get_cognito_provisioning_service() -> CognitoProvisioningService:
    return CognitoProvisioningService()


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"code": code, "message": message},
    )


def _response(record: AccessRequest) -> AccessRequestResponse:
    return AccessRequestResponse(
        id=record.id,
        full_name=record.full_name,
        work_email=record.work_email,
        company=record.company,
        status=record.status,
        reviewed_by_user_id=record.reviewed_by_user_id,
        cognito_username=record.cognito_username,
        failure_reason=record.failure_reason,
        created_at=record.created_at,
        reviewed_at=record.reviewed_at,
        provisioned_at=record.provisioned_at,
        updated_at=record.updated_at,
    )


@router.post(
    "",
    response_model=AccessRequestSubmissionResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def submit_access_request(
    request: AccessRequestCreate,
    db: Session = Depends(get_db),
):
    existing = (
        db.query(AccessRequest)
        .filter(AccessRequest.work_email == request.work_email)
        .first()
    )
    if existing is not None:
        return AccessRequestSubmissionResponse(message=_SUBMISSION_MESSAGE)

    record = AccessRequest(
        full_name=request.full_name,
        work_email=request.work_email,
        company=request.company,
        status=AccessRequestStatus.PENDING.value,
    )
    db.add(record)
    try:
        db.commit()
    except IntegrityError:
        # A concurrent duplicate request receives the same neutral response;
        # the public endpoint does not disclose whether an email is present.
        db.rollback()
    except SQLAlchemyError as exc:
        db.rollback()
        raise _error(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "DATABASE_UNAVAILABLE",
            "Unable to submit the access request.",
        ) from exc

    return AccessRequestSubmissionResponse(message=_SUBMISSION_MESSAGE)


@router.get("", response_model=list[AccessRequestResponse])
def list_access_requests(
    request_status: AccessRequestStatus | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_admin_user),
):
    query = db.query(AccessRequest)
    if request_status is not None:
        query = query.filter(AccessRequest.status == request_status.value)
    records = query.order_by(AccessRequest.created_at.asc()).all()
    return [_response(record) for record in records]


@router.post("/{request_id}/approve", response_model=AccessRequestResponse)
def approve_access_request(
    request_id: str,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin_user),
    provisioning_service: CognitoProvisioningService = Depends(
        get_cognito_provisioning_service
    ),
):
    record = db.get(AccessRequest, request_id)
    if record is None:
        raise _error(
            status.HTTP_404_NOT_FOUND,
            "ACCESS_REQUEST_NOT_FOUND",
            "Access request was not found.",
        )
    if record.status == AccessRequestStatus.PROVISIONED.value:
        return _response(record)
    if record.status == AccessRequestStatus.REJECTED.value:
        raise _error(
            status.HTTP_409_CONFLICT,
            "ACCESS_REQUEST_REJECTED",
            "A rejected access request cannot be approved.",
        )

    now = datetime.now(timezone.utc)
    record.status = AccessRequestStatus.APPROVED.value
    record.reviewed_by_user_id = admin.id
    record.reviewed_at = now
    record.failure_reason = None
    try:
        db.commit()
        db.refresh(record)
    except SQLAlchemyError as exc:
        db.rollback()
        raise _error(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "DATABASE_UNAVAILABLE",
            "Unable to approve the access request.",
        ) from exc

    try:
        username = provisioning_service.provision_user(
            email=record.work_email,
            full_name=record.full_name,
        )
    except CognitoProvisioningError as exc:
        record.status = AccessRequestStatus.FAILED.value
        record.failure_reason = str(exc)
        try:
            db.commit()
        except SQLAlchemyError:
            db.rollback()
        raise _error(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "COGNITO_PROVISIONING_FAILED",
            "The request was approved, but the user could not be provisioned.",
        ) from exc

    record.status = AccessRequestStatus.PROVISIONED.value
    record.cognito_username = username
    record.provisioned_at = datetime.now(timezone.utc)
    record.failure_reason = None
    try:
        db.commit()
        db.refresh(record)
    except SQLAlchemyError as exc:
        db.rollback()
        raise _error(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "DATABASE_UNAVAILABLE",
            "The user was provisioned, but the request status could not be saved.",
        ) from exc

    return _response(record)


@router.post("/{request_id}/reject", response_model=AccessRequestResponse)
def reject_access_request(
    request_id: str,
    rejection: RejectAccessRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(get_current_admin_user),
):
    record = db.get(AccessRequest, request_id)
    if record is None:
        raise _error(
            status.HTTP_404_NOT_FOUND,
            "ACCESS_REQUEST_NOT_FOUND",
            "Access request was not found.",
        )
    if record.status == AccessRequestStatus.PROVISIONED.value:
        raise _error(
            status.HTTP_409_CONFLICT,
            "ACCESS_REQUEST_PROVISIONED",
            "A provisioned access request cannot be rejected.",
        )

    record.status = AccessRequestStatus.REJECTED.value
    record.reviewed_by_user_id = admin.id
    record.reviewed_at = datetime.now(timezone.utc)
    record.failure_reason = rejection.reason
    try:
        db.commit()
        db.refresh(record)
    except SQLAlchemyError as exc:
        db.rollback()
        raise _error(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "DATABASE_UNAVAILABLE",
            "Unable to reject the access request.",
        ) from exc

    return _response(record)
