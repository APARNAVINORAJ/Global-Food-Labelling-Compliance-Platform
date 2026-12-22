"""
Language model access, behind an interface.

The backend speaks Bedrock only - Groq and Anthropic were comparison points
during the phase one prototype and stay in ingestion/ if wanted there. The
Protocol is what keeps the provider swappable; only one implementation lives
here.
"""
from __future__ import annotations

from typing import Protocol

from app.core.config import get_aws_region, get_bedrock_model_id
from app.services.integration_errors import IntegrationModelUnavailableError

from .bedrock import Completion, bedrock_runtime_client, completion_from_converse, converse

__all__ = ["Completion", "LLM", "BedrockLLM"]


class LLM(Protocol):
    def complete(self, prompt: str) -> Completion: ...


class BedrockLLM:
    """Amazon Bedrock, Converse API only. Model id comes from config
    (BEDROCK_MODEL_ID) or an explicit constructor argument; there is
    deliberately no baked-in default, since Bedrock model ids are region
    specific and only enabled ones will actually work.
    """

    def __init__(self, model: str | None = None, region: str | None = None) -> None:
        self.model = model or get_bedrock_model_id()
        if not self.model:
            raise IntegrationModelUnavailableError(
                "BEDROCK_MODEL_ID is not configured. Bedrock model ids are "
                "region specific: list what is enabled in your account with "
                "boto3's bedrock.list_foundation_models(), or check Bedrock > "
                "Model access in the console, then set BEDROCK_MODEL_ID to "
                "one of the ids returned."
            )
        self.region = region or get_aws_region()
        self.client = bedrock_runtime_client(self.region)

    def complete(self, prompt: str) -> Completion:
        response = converse(
            self.client, self.model, self.region,
            content=[{"text": prompt}],
            max_tokens=1500,
        )
        return completion_from_converse(response, self.model)
