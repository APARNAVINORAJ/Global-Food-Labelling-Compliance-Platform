from fastapi import APIRouter, HTTPException, status

from app.services.regulatory_storage import (
    RegulatoryCountryNotSupportedError,
    RegulatoryStorageError,
    RegulatoryStorageService,
)


router = APIRouter(
    prefix="/api/v1/regulations",
    tags=["Regulations"],
)


@router.get("/storage/status")
def regulatory_storage_status():
    service = RegulatoryStorageService()

    if not service.storage_available():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Regulatory storage is unavailable.",
        )

    return {
        "status": "ok",
        "storage": "S3",
    }


@router.get("/{country_code}")
def list_regulatory_documents(country_code: str):
    service = RegulatoryStorageService()

    try:
        documents = service.list_documents(country_code)

        return {
            "country": country_code.upper(),
            "total": len(documents),
            "documents": documents,
        }

    except RegulatoryCountryNotSupportedError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )

    except RegulatoryStorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        )