import json

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import (
    get_aws_region,
    get_bedrock_embedding_dimensions,
    get_bedrock_embedding_model_id,
    get_bedrock_embedding_normalize,
)


class EmbeddingServiceError(Exception):
    """Raised when a text embedding cannot be generated."""


class BedrockEmbeddingService:
    """Generates vector embeddings using Amazon Bedrock."""

    def __init__(
        self,
        bedrock_client=None,
        model_id: str | None = None,
        dimensions: int | None = None,
        normalize: bool | None = None,
    ):
        self.model_id = (
            model_id or get_bedrock_embedding_model_id()
        )
        self.dimensions = (
            get_bedrock_embedding_dimensions()
            if dimensions is None
            else dimensions
        )
        self.normalize = (
            get_bedrock_embedding_normalize()
            if normalize is None
            else normalize
        )

        self.client = bedrock_client or boto3.client(
            "bedrock-runtime",
            region_name=get_aws_region(),
        )

    def generate_embedding(self, text: str) -> list[float]:
        if not text or not text.strip():
            raise EmbeddingServiceError(
                "Text is required to generate an embedding."
            )

        request_body = {
            "inputText": text.strip(),
            "dimensions": self.dimensions,
            "normalize": self.normalize,
        }

        try:
            response = self.client.invoke_model(
                modelId=self.model_id,
                body=json.dumps(request_body),
                contentType="application/json",
                accept="application/json",
            )

            response_body = json.loads(
                response["body"].read().decode("utf-8")
            )

            embedding = response_body.get("embedding")

            if not embedding:
                raise EmbeddingServiceError(
                    "Bedrock returned an empty embedding."
                )

            return embedding

        except (ClientError, BotoCoreError) as exc:
            raise EmbeddingServiceError(
                "Unable to generate text embedding."
            ) from exc

        except (
            KeyError,
            ValueError,
            json.JSONDecodeError,
        ) as exc:
            raise EmbeddingServiceError(
                "Invalid response received from Bedrock."
            ) from exc
