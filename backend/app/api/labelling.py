from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from starlette.concurrency import run_in_threadpool

from app.api.compliance import _error, get_compliance_ai_service
from app.auth.dependencies import get_current_user
from app.models.user import User
from app.schemas.food_label import FoodLabelData, FoodLabelResponse
from app.schemas.integration import ExtractLabelResponse
from app.services.ai.protocol import ComplianceAiService
from app.services.integration_errors import IntegrationModelUnavailableError
from app.services.label_normalisation import normalise_food_label
from app.services.label_input import (
    ImageTooLargeError,
    InvalidImageFileError,
    InvalidImageTypeError,
    process_image_upload,
    DocumentTooLargeError,
    InvalidDocumentFileError,
    InvalidDocumentTypeError,
    process_document_upload,
)


router = APIRouter(
    prefix="/labelling",
    tags=["Labelling"],
)


@router.get("")
def labelling_status():
    return {
        "status": "ready",
        "module": "labelling",
    }


@router.post(
    "/manual",
    response_model=FoodLabelResponse,
)
def submit_manual_food_label(label: FoodLabelData):
    label_with_source = label.model_copy(
        update={
            "source_type": "manual",
        }
    )

    normalised_label = normalise_food_label(label_with_source)

    return FoodLabelResponse(
        status="success",
        message="Manual food label data received successfully.",
        data=normalised_label,
    )


@router.post(
    "/image",
    response_model=ExtractLabelResponse,
)
async def upload_food_label_image(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    ai_service: ComplianceAiService = Depends(get_compliance_ai_service),
):
    try:
        await process_image_upload(file=file)
        await file.seek(0)
        image_bytes = await file.read()
        media_type = (file.content_type or "").split(";")[0].strip().lower()
        return await run_in_threadpool(
            ai_service.extract_label,
            image_bytes,
            media_type,
        )

    except (
        InvalidImageTypeError,
        InvalidImageFileError,
        ImageTooLargeError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"code": "INVALID_REQUEST", "message": str(exc)},
        ) from exc
    except IntegrationModelUnavailableError as exc:
        raise _error(
            status.HTTP_502_BAD_GATEWAY,
            "MODEL_UNAVAILABLE",
            str(exc),
        ) from exc

@router.post(
    "/document",
    response_model=FoodLabelResponse,
)
async def upload_food_label_document(
    file: UploadFile = File(...),
    country_code: str = Form("AU"),
):
    try:
        label = await process_document_upload(
            file=file,
            country_code=country_code,
        )

        label = normalise_food_label(label)

        return FoodLabelResponse(
            status="success",
            message="Food label document uploaded and processed successfully.",
            data=label,
        )

    except (
        InvalidDocumentTypeError,
        InvalidDocumentFileError,
        DocumentTooLargeError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
