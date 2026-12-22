import json
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import get_aws_region


class SecretsManagerError(Exception):
    """Raised when an AWS secret cannot be retrieved or parsed."""


def get_secret(
    secret_name: str,
    region: str | None = None,
) -> dict[str, Any]:
    """
    Retrieve and decode a JSON secret from AWS Secrets Manager.
    """

    if not secret_name:
        raise SecretsManagerError(
            "AWS secret name is required."
        )

    client = boto3.client(
        "secretsmanager",
        region_name=region or get_aws_region(),
    )

    try:
        response = client.get_secret_value(
            SecretId=secret_name,
        )
    except (ClientError, BotoCoreError) as exc:
        raise SecretsManagerError(
            f"Unable to retrieve AWS secret: {secret_name}"
        ) from exc

    secret_string = response.get("SecretString")

    if not secret_string:
        raise SecretsManagerError(
            f"AWS secret does not contain SecretString: {secret_name}"
        )

    try:
        secret = json.loads(secret_string)
    except json.JSONDecodeError as exc:
        raise SecretsManagerError(
            f"AWS secret is not valid JSON: {secret_name}"
        ) from exc

    if not isinstance(secret, dict):
        raise SecretsManagerError(
            f"AWS secret must contain a JSON object: {secret_name}"
        )

    return secret