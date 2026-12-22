import json
from unittest.mock import MagicMock, patch

import pytest
from botocore.exceptions import ClientError

from app.services.secrets_manager import (
    SecretsManagerError,
    get_secret,
)


def test_get_secret_returns_decoded_json():
    secret_data = {
        "host": "rds.example.com",
        "port": 5432,
        "dbname": "gfl_db",
        "username": "gfl_user",
        "password": "secret-password",
    }

    mock_client = MagicMock()
    mock_client.get_secret_value.return_value = {
        "SecretString": json.dumps(secret_data)
    }

    with patch(
        "app.services.secrets_manager.boto3.client",
        return_value=mock_client,
    ):
        result = get_secret(
            "gfl/database",
            region="ap-southeast-2",
        )

    assert result == secret_data

    mock_client.get_secret_value.assert_called_once_with(
        SecretId="gfl/database"
    )


def test_get_secret_requires_secret_name():
    with pytest.raises(
        SecretsManagerError,
        match="AWS secret name is required",
    ):
        get_secret("")


def test_get_secret_handles_aws_error():
    mock_client = MagicMock()

    mock_client.get_secret_value.side_effect = ClientError(
        {
            "Error": {
                "Code": "ResourceNotFoundException",
                "Message": "Secret not found",
            }
        },
        "GetSecretValue",
    )

    with patch(
        "app.services.secrets_manager.boto3.client",
        return_value=mock_client,
    ):
        with pytest.raises(
            SecretsManagerError,
            match="Unable to retrieve AWS secret",
        ):
            get_secret(
                "missing-secret",
                region="ap-southeast-2",
            )


def test_get_secret_rejects_missing_secret_string():
    mock_client = MagicMock()
    mock_client.get_secret_value.return_value = {}

    with patch(
        "app.services.secrets_manager.boto3.client",
        return_value=mock_client,
    ):
        with pytest.raises(
            SecretsManagerError,
            match="does not contain SecretString",
        ):
            get_secret(
                "gfl/database",
                region="ap-southeast-2",
            )


def test_get_secret_rejects_invalid_json():
    mock_client = MagicMock()
    mock_client.get_secret_value.return_value = {
        "SecretString": "not-valid-json"
    }

    with patch(
        "app.services.secrets_manager.boto3.client",
        return_value=mock_client,
    ):
        with pytest.raises(
            SecretsManagerError,
            match="not valid JSON",
        ):
            get_secret(
                "gfl/database",
                region="ap-southeast-2",
            )


def test_get_secret_requires_json_object():
    mock_client = MagicMock()
    mock_client.get_secret_value.return_value = {
        "SecretString": json.dumps(
            ["not", "an", "object"]
        )
    }

    with patch(
        "app.services.secrets_manager.boto3.client",
        return_value=mock_client,
    ):
        with pytest.raises(
            SecretsManagerError,
            match="must contain a JSON object",
        ):
            get_secret(
                "gfl/database",
                region="ap-southeast-2",
            )