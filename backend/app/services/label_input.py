from io import BytesIO

from fastapi import UploadFile
from PIL import Image, UnidentifiedImageError
from docx import Document
from pypdf import PdfReader

from app.schemas.food_label import FoodLabelData


ALLOWED_IMAGE_CONTENT_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
}

MAX_IMAGE_SIZE_BYTES = 8 * 1024 * 1024


class LabelInputError(Exception):
    """Base exception for food label input processing."""


class InvalidImageTypeError(LabelInputError):
    """Raised when an unsupported image type is uploaded."""


class InvalidImageFileError(LabelInputError):
    """Raised when the uploaded file is not a valid image."""


class ImageTooLargeError(LabelInputError):
    """Raised when an uploaded image exceeds the size limit."""


async def process_image_upload(
    file: UploadFile,
    country_code: str = "AU",
) -> FoodLabelData:
    if file.content_type not in ALLOWED_IMAGE_CONTENT_TYPES:
        raise InvalidImageTypeError(
            "Only JPG, JPEG, PNG and WebP image files are supported."
        )

    file_bytes = await file.read()

    if not file_bytes:
        raise InvalidImageFileError(
            "The uploaded image is empty."
        )

    if len(file_bytes) > MAX_IMAGE_SIZE_BYTES:
        raise ImageTooLargeError(
            "The uploaded image exceeds the 8 MB size limit."
        )

    try:
        image = Image.open(BytesIO(file_bytes))
        image.verify()

    except (UnidentifiedImageError, OSError) as exc:
        raise InvalidImageFileError(
            "The uploaded file is not a valid image."
        ) from exc

    return FoodLabelData(
        country_code=country_code.upper(),
        source_type="image",
        source_filename=file.filename,
    )

ALLOWED_DOCUMENT_CONTENT_TYPES = {
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}

MAX_DOCUMENT_SIZE_BYTES = 10 * 1024 * 1024


class InvalidDocumentTypeError(LabelInputError):
    """Raised when an unsupported document type is uploaded."""


class InvalidDocumentFileError(LabelInputError):
    """Raised when the uploaded document cannot be processed."""


class DocumentTooLargeError(LabelInputError):
    """Raised when an uploaded document exceeds the size limit."""

async def process_document_upload(
    file: UploadFile,
    country_code: str = "AU",
) -> FoodLabelData:
    if file.content_type not in ALLOWED_DOCUMENT_CONTENT_TYPES:
        raise InvalidDocumentTypeError(
            "Only PDF and DOCX documents are supported."
        )

    file_bytes = await file.read()

    if not file_bytes:
        raise InvalidDocumentFileError(
            "The uploaded document is empty."
        )

    if len(file_bytes) > MAX_DOCUMENT_SIZE_BYTES:
        raise DocumentTooLargeError(
            "The uploaded document exceeds the 10 MB size limit."
        )

    extracted_text = ""

    try:
        if file.content_type == "application/pdf":
            reader = PdfReader(BytesIO(file_bytes))

            extracted_text = "\n".join(
                page.extract_text() or ""
                for page in reader.pages
            )

        elif (
            file.content_type
            == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        ):
            document = Document(BytesIO(file_bytes))

            extracted_text = "\n".join(
                paragraph.text
                for paragraph in document.paragraphs
                if paragraph.text.strip()
            )

    except Exception as exc:
        raise InvalidDocumentFileError(
            "The uploaded document could not be processed."
        ) from exc

    return FoodLabelData(
        country_code=country_code.upper(),
        label_text=extracted_text.strip() or None,
        source_type="document",
        source_filename=file.filename,
    )
