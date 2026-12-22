from typing import Any

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth.cognito import (
    CognitoAuthenticationError,
    CognitoTokenExpiredError,
    CognitoTokenVerifier,
    CognitoUserInfoService,
    CognitoUserInfoUnavailableError,
)
from app.core.config import get_cognito_admin_group, get_cognito_user_group
from app.models.database import get_db
from app.models.user import User, UserRole


bearer_scheme = HTTPBearer(auto_error=False)


def get_token_verifier() -> CognitoTokenVerifier:
    """
    Create the Cognito token verifier.

    Kept as a FastAPI dependency so it can be replaced easily
    during automated testing.
    """
    try:
        return CognitoTokenVerifier()
    except CognitoAuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "code": "AUTHENTICATION_UNAVAILABLE",
                "message": "Authentication service is not configured.",
            },
        ) from exc


def get_cognito_user_info_service() -> CognitoUserInfoService:
    return CognitoUserInfoService()


def get_bearer_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> str:
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "UNAUTHENTICATED",
                "message": "Authentication required.",
            },
            headers={"WWW-Authenticate": "Bearer"},
        )
    return credentials.credentials


def get_current_cognito_claims(
    access_token: str = Depends(get_bearer_token),
    verifier: CognitoTokenVerifier = Depends(get_token_verifier),
) -> dict[str, Any]:
    """
    Validate the Cognito Bearer token and return trusted JWT claims.
    """

    try:
        return verifier.verify_access_token(access_token)

    except CognitoTokenExpiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "TOKEN_EXPIRED", "message": str(exc)},
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    except CognitoAuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "UNAUTHENTICATED", "message": str(exc)},
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def get_current_user(
    claims: dict[str, Any] = Depends(get_current_cognito_claims),
    access_token: str = Depends(get_bearer_token),
    user_info_service: CognitoUserInfoService = Depends(
        get_cognito_user_info_service
    ),
    db: Session = Depends(get_db),
) -> User:
    """
    Resolve or provision the Cognito identity as a local database user.
    """

    cognito_sub = claims.get("sub")

    if not cognito_sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "UNAUTHENTICATED",
                "message": "Authenticated user identity is missing.",
            },
        )

    groups_claim = claims.get("cognito:groups") or []
    if isinstance(groups_claim, str):
        groups = {groups_claim}
    else:
        groups = {str(group) for group in groups_claim}

    user_group = get_cognito_user_group()
    admin_group = get_cognito_admin_group()
    if not groups.intersection({user_group, admin_group}):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "ACCESS_NOT_APPROVED",
                "message": "This account has not been approved for application access.",
            },
        )

    effective_role = (
        UserRole.ADMIN.value
        if admin_group in groups
        else UserRole.USER.value
    )

    user = (
        db.query(User)
        .filter(User.cognito_sub == cognito_sub)
        .first()
    )

    if user is None:
        email = claims.get("email")
        user_attributes: dict[str, str] = {}
        if not email:
            try:
                user_attributes = user_info_service.get_attributes(access_token)
            except CognitoAuthenticationError as exc:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail={"code": "UNAUTHENTICATED", "message": str(exc)},
                    headers={"WWW-Authenticate": "Bearer"},
                ) from exc
            except CognitoUserInfoUnavailableError as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail={
                        "code": "AUTHENTICATION_UNAVAILABLE",
                        "message": str(exc),
                    },
                ) from exc
            email = user_attributes.get("email")

        if not email:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={
                    "code": "UNAUTHENTICATED",
                    "message": "Authenticated user email is missing.",
                },
            )

        user = db.query(User).filter(User.email == email).first()

        try:
            if user is None:
                user = User(
                    cognito_sub=cognito_sub,
                    email=email,
                    password_hash=None,
                    role=effective_role,
                    first_name=(
                        claims.get("given_name")
                        or user_attributes.get("given_name")
                        or "User"
                    ),
                    last_name=(
                        claims.get("family_name")
                        or user_attributes.get("family_name")
                        or ""
                    ),
                )
                db.add(user)
            else:
                user.cognito_sub = cognito_sub

            db.commit()
            db.refresh(user)
        except SQLAlchemyError as exc:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={
                    "code": "DATABASE_UNAVAILABLE",
                    "message": "Unable to provision the authenticated user.",
                },
            ) from exc

    if user.role != effective_role:
        try:
            user.role = effective_role
            db.commit()
            db.refresh(user)
        except SQLAlchemyError as exc:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={
                    "code": "DATABASE_UNAVAILABLE",
                    "message": "Unable to synchronize user access.",
                },
            ) from exc

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "USER_INACTIVE",
                "message": "User account is inactive.",
            },
        )

    return user


def get_current_admin_user(
    current_user: User = Depends(get_current_user),
) -> User:
    if current_user.role != UserRole.ADMIN.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "ADMIN_REQUIRED",
                "message": "Administrator access is required.",
            },
        )
    return current_user
