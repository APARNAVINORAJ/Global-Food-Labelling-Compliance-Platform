"""
Shared Amazon Bedrock Converse API helpers, imported by both llm.py and
vision.py so a bad or disabled model id, or missing credentials, produce the
same clear error regardless of which one hit it.

Converse API only - no Knowledge Bases, no managed chunking, no vector store,
no agents. Credentials go through the standard boto3 chain (environment
variables, ~/.aws/credentials, an instance or container role, SSO, ...) and
are never read or logged here directly.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.services.integration_errors import IntegrationModelUnavailableError


@dataclass
class Completion:
    text: str
    input_tokens: int
    output_tokens: int
    model: str


def bedrock_runtime_client(region: str | None):
    """A boto3 client is cheap to construct and does not itself contact AWS,
    so building it eagerly does not cost a round trip; the credential and
    region chain is only actually walked on the first real call, which is
    where IntegrationModelUnavailableError actually surfaces."""
    import boto3
    from botocore.exceptions import NoRegionError

    try:
        return boto3.client("bedrock-runtime", region_name=region)
    except NoRegionError as e:
        raise IntegrationModelUnavailableError(
            "No AWS region is configured for Bedrock. Set AWS_REGION, or "
            "configure a default region for the AWS credentials in use."
        ) from e


def converse(client, model: str, region: str | None, content: list[dict], max_tokens: int) -> dict:
    """Shared Converse call plus error translation, so a bad or disabled
    model id, or missing credentials, produce the same
    IntegrationModelUnavailableError regardless of whether it is the text or
    the vision path that hit it."""
    from botocore.exceptions import ClientError, NoCredentialsError

    try:
        return client.converse(
            modelId=model,
            messages=[{"role": "user", "content": content}],
            inferenceConfig={"maxTokens": max_tokens, "temperature": 0},
        )
    except NoCredentialsError as e:
        raise IntegrationModelUnavailableError(
            f"AWS credentials are not configured, so Bedrock model '{model}' "
            "could not be invoked. Set them up through the standard AWS "
            "credential chain: environment variables, ~/.aws/credentials, "
            "an instance/container role, or `aws sso login`."
        ) from e
    except ClientError as e:
        code = e.response.get("Error", {}).get("Code", "")
        detail = e.response.get("Error", {}).get("Message", "")
        raise IntegrationModelUnavailableError(
            f"Bedrock model '{model}' could not be invoked in region "
            f"'{region or '(default)'}' ({code}): {detail} Check Bedrock > "
            "Model access for that region in the console, or list what is "
            "actually enabled with boto3's bedrock.list_foundation_models(). "
            "Some model ids need an inference profile ID or ARN rather than "
            "the bare model id."
        ) from e


def completion_from_converse(response: dict, model: str) -> Completion:
    """Maps a Converse response onto the shared Completion shape.

    A pure function of the response dict, independent of botocore, so the
    mapping can be tested against a canned response literal instead of a
    mocked client.
    """
    blocks = response["output"]["message"]["content"]
    text = "".join(block.get("text", "") for block in blocks)
    usage = response["usage"]
    return Completion(
        text=text,
        input_tokens=usage["inputTokens"],
        output_tokens=usage["outputTokens"],
        model=model,
    )
