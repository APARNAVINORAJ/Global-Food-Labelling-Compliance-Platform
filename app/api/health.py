from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.database import get_db


router = APIRouter(
    prefix="/health",
    tags=["Health"],
)


@router.get("")
def health_check():
    """
    Lightweight application health check.

    Confirms that the FastAPI application is running without depending
    on external services such as PostgreSQL.
    """

    return {
        "status": "healthy",
        "application": "running",
    }


@router.get("/db")
def database_health_check(
    db: Session = Depends(get_db),
):
    """
    Check whether the backend can communicate with PostgreSQL.
    """

    try:
        db.execute(text("SELECT 1"))

    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connection unavailable.",
        ) from exc

    return {
        "status": "healthy",
        "database": "connected",
    }