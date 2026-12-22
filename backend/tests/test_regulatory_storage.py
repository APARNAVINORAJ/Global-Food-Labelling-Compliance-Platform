from unittest.mock import MagicMock

import pytest

from app.services.regulatory_storage import (
    RegulatoryCountryNotSupportedError,
    RegulatoryStorageService,
)


def create_mock_service():
    mock_s3 = MagicMock()
    service = RegulatoryStorageService(s3_client=mock_s3)
    service.bucket_name = "test-regulatory-bucket"
    return service, mock_s3


def test_country_prefix():
    service, _ = create_mock_service()

    prefix = service._country_prefix("AU")

    assert prefix == "regulations/australia/"


def test_country_code_is_case_insensitive():
    service, _ = create_mock_service()

    prefix = service._country_prefix("au")

    assert prefix == "regulations/australia/"


def test_unsupported_country():
    service, _ = create_mock_service()

    with pytest.raises(RegulatoryCountryNotSupportedError):
        service._country_prefix("XX")


def test_storage_available():
    service, mock_s3 = create_mock_service()

    mock_s3.head_bucket.return_value = {}

    result = service.storage_available()

    assert result is True


def test_list_documents():
    service, mock_s3 = create_mock_service()

    paginator = MagicMock()

    paginator.paginate.return_value = [
        {
            "Contents": [
                {
                    "Key": "regulations/australia/labelling/sample.pdf",
                    "Size": 5000,
                }
            ]
        }
    ]

    mock_s3.get_paginator.return_value = paginator

    documents = service.list_documents("AU")

    assert len(documents) == 1
    assert documents[0]["country"] == "Australia"
    assert documents[0]["document_name"] == "sample.pdf"
    assert documents[0]["document_type"] == "labelling"