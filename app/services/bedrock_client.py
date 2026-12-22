import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import (
    get_aws_region,
    get_bedrock_model_id,
)


class BedrockClientError(Exception):
    """Base exception for AWS Bedrock client operations."""


class BedrockConfigurationError(BedrockClientError):
    """Raised when Bedrock configuration is incomplete."""


class BedrockAccessError(BedrockClientError):
    """Raised when AWS Bedrock cannot be accessed."""


class BedrockModelNotAvailableError(BedrockClientError):
    """Raised when the configured Bedrock model is not available."""


class BedrockClient:
    def __init__(
        self,
        bedrock_client=None,
        runtime_client=None,
    ):
        self.region = get_aws_region()
        self.model_id = get_bedrock_model_id()

        self.bedrock_client = bedrock_client or boto3.client(
            "bedrock",
            region_name=self.region,
        )

        self.runtime_client = runtime_client or boto3.client(
            "bedrock-runtime",
            region_name=self.region,
        )

    def list_available_models(self) -> list[dict]:
        try:
            response = self.bedrock_client.list_foundation_models()

        except (BotoCoreError, ClientError) as exc:
            raise BedrockAccessError(
                "Unable to access AWS Bedrock."
            ) from exc

        models = []

        for model in response.get("modelSummaries", []):
            models.append(
                {
                    "model_id": model.get("modelId"),
                    "model_name": model.get("modelName"),
                    "provider_name": model.get("providerName"),
                    "input_modalities": model.get(
                        "inputModalities",
                        [],
                    ),
                    "output_modalities": model.get(
                        "outputModalities",
                        [],
                    ),
                }
            )

        return models

    def verify_access(self) -> dict:
        models = self.list_available_models()

        result = {
            "status": "available",
            "region": self.region,
            "available_model_count": len(models),
            "configured_model_id": self.model_id or None,
        }

        if not self.model_id:
            result["model_configured"] = False
            return result

        available_model_ids = {
            model["model_id"]
            for model in models
            if model["model_id"]
        }

        if self.model_id not in available_model_ids:
            raise BedrockModelNotAvailableError(
                f"Configured Bedrock model '{self.model_id}' "
                f"is not available in region '{self.region}'."
            )

        result["model_configured"] = True
        result["model_available"] = True

        return result