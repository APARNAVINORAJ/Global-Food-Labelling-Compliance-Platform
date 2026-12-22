from unittest.mock import Mock

import pytest
from botocore.exceptions import ClientError

from app.services.ai_service import (
    AIInvocationError,
    AIResponseError,
    AIServiceError,
    BedrockAIService,
)
from app.services.bedrock_client import (
    BedrockClient,
    BedrockConfigurationError,
)


def create_mock_bedrock_client():
    bedrock_api = Mock()
    runtime_api = Mock()

    client = BedrockClient(
        bedrock_client=bedrock_api,
        runtime_client=runtime_api,
    )

    client.model_id = "test-model"

    return client


def test_build_compliance_prompt():
    client = create_mock_bedrock_client()
    service = BedrockAIService(client)

    prompt = service.build_compliance_prompt(
        label_text="Ingredients: milk, sugar",
        country_code="AU",
        regulatory_context="Mock regulatory information",
    )

    assert "Ingredients: milk, sugar" in prompt
    assert "AU" in prompt
    assert "Mock regulatory information" in prompt


def test_successful_model_invocation():
    client = create_mock_bedrock_client()

    client.runtime_client.converse.return_value = {
        "output": {
            "message": {
                "content": [
                    {
                        "text": "The food label requires review."
                    }
                ]
            }
        }
    }

    service = BedrockAIService(client)

    result = service.invoke_model(
        prompt="Analyse this food label."
    )

    assert result == "The food label requires review."

    client.runtime_client.converse.assert_called_once()


def test_missing_model_configuration():
    client = create_mock_bedrock_client()
    client.model_id = ""

    service = BedrockAIService(client)

    with pytest.raises(BedrockConfigurationError):
        service.invoke_model(
            prompt="Analyse this food label."
        )


def test_bedrock_invocation_error():
    client = create_mock_bedrock_client()

    client.runtime_client.converse.side_effect = ClientError(
        {
            "Error": {
                "Code": "AccessDeniedException",
                "Message": "Access denied",
            }
        },
        "Converse",
    )

    service = BedrockAIService(client)

    with pytest.raises(AIInvocationError):
        service.invoke_model(
            prompt="Analyse this food label."
        )


def test_invalid_bedrock_response():
    client = create_mock_bedrock_client()

    client.runtime_client.converse.return_value = {
        "unexpected": "response"
    }

    service = BedrockAIService(client)

    with pytest.raises(AIResponseError):
        service.invoke_model(
            prompt="Analyse this food label."
        )


def test_empty_label_text():
    client = create_mock_bedrock_client()
    service = BedrockAIService(client)

    with pytest.raises(AIServiceError):
        service.analyse_food_label(
            label_text=""
        )