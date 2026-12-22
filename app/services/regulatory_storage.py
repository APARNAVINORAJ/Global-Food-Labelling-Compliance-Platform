from pathlib import Path

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import (
    get_aws_region,
    get_regulatory_s3_bucket,
    get_regulatory_s3_prefix,
)


SUPPORTED_COUNTRIES = {
    "AU": {
        "name": "Australia",
        "folder": "australia",
        "jurisdiction": "Australia",
    }
}


class RegulatoryStorageError(Exception):
    """Base exception for regulatory storage operations."""


class RegulatoryCountryNotSupportedError(RegulatoryStorageError):
    """Raised when a country is not currently supported."""


class RegulatoryDocumentNotFoundError(RegulatoryStorageError):
    """Raised when a regulatory document cannot be found."""


class RegulatoryStorageService:
    def __init__(self, s3_client=None):
        self.bucket_name = get_regulatory_s3_bucket()
        self.prefix = get_regulatory_s3_prefix().strip("/")

        self.s3_client = s3_client or boto3.client(
            "s3",
            region_name=get_aws_region(),
        )

    def _get_country(self, country_code: str) -> dict:
        code = country_code.upper().strip()

        country = SUPPORTED_COUNTRIES.get(code)

        if not country:
            raise RegulatoryCountryNotSupportedError(
                f"Country '{country_code}' is not currently supported."
            )

        return country

    def _country_prefix(self, country_code: str) -> str:
        country = self._get_country(country_code)

        return f"{self.prefix}/{country['folder']}/"

    def list_documents(self, country_code: str) -> list[dict]:
        country = self._get_country(country_code)
        country_prefix = self._country_prefix(country_code)

        if not self.bucket_name:
            raise RegulatoryStorageError(
                "Regulatory S3 bucket is not configured."
            )

        try:
            paginator = self.s3_client.get_paginator("list_objects_v2")

            pages = paginator.paginate(
                Bucket=self.bucket_name,
                Prefix=country_prefix,
            )

            documents = []

            for page in pages:
                for item in page.get("Contents", []):
                    key = item["Key"]

                    if key.endswith("/"):
                        continue

                    if key.endswith("metadata.json"):
                        continue

                    path = Path(key)

                    documents.append(
                        {
                            "country": country["name"],
                            "jurisdiction": country["jurisdiction"],
                            "document_name": path.name,
                            "document_type": path.parent.name,
                            "s3_key": key,
                            "file_type": path.suffix.lower().replace(".", ""),
                            "size": item.get("Size"),
                        }
                    )

            return documents

        except (ClientError, BotoCoreError) as exc:
            raise RegulatoryStorageError(
                "Unable to retrieve regulatory documents."
            ) from exc

    def get_document(
        self,
        country_code: str,
        document_key: str,
    ) -> bytes:
        country_prefix = self._country_prefix(country_code)

        if not document_key.startswith(country_prefix):
            raise RegulatoryStorageError(
                "Requested document does not belong to the selected jurisdiction."
            )

        try:
            response = self.s3_client.get_object(
                Bucket=self.bucket_name,
                Key=document_key,
            )

            return response["Body"].read()

        except ClientError as exc:
            error_code = exc.response.get("Error", {}).get("Code")

            if error_code in ("NoSuchKey", "404"):
                raise RegulatoryDocumentNotFoundError(
                    f"Document '{document_key}' was not found."
                ) from exc

            raise RegulatoryStorageError(
                "Unable to retrieve regulatory document."
            ) from exc

        except BotoCoreError as exc:
            raise RegulatoryStorageError(
                "Unable to communicate with regulatory storage."
            ) from exc

    def storage_available(self) -> bool:
        if not self.bucket_name:
            return False

        try:
            self.s3_client.head_bucket(
                Bucket=self.bucket_name,
            )
            return True

        except (ClientError, BotoCoreError):
            return False