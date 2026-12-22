from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import (
    get_bedrock_max_tokens,
    get_bedrock_temperature,
)
from app.services.bedrock_client import (
    BedrockClient,
    BedrockConfigurationError,
)


class AIServiceError(Exception):
    """Base exception for AI service operations."""


class AIInvocationError(AIServiceError):
    """Raised when the Bedrock model invocation fails."""


class AIResponseError(AIServiceError):
    """Raised when Bedrock returns an invalid response."""


class BedrockAIService:
    def __init__(self, bedrock_client: BedrockClient | None = None):
        self.client = bedrock_client or BedrockClient()
        self.max_tokens = get_bedrock_max_tokens()
        self.temperature = get_bedrock_temperature()

    def build_compliance_prompt(
        self,
        label_text: str,
        country_code: str = "AU",
        regulatory_context: str | None = None,
    ) -> str:
        prompt = (
            "Analyse the following food label information for "
            f"labelling compliance in {country_code}.\n\n"
            f"Food label information:\n{label_text.strip()}"
        )

        if regulatory_context:
            prompt += (
                "\n\nRelevant regulatory information:\n"
                f"{regulatory_context.strip()}"
            )

        prompt += (
            "\n\nIdentify potential compliance issues clearly and "
            "only use the information provided."
        )

        return prompt

    def invoke_model(
        self,
        prompt: str,
        system_prompt: str | None = None,
    ) -> str:
        if not self.client.model_id:
            raise BedrockConfigurationError(
                "BEDROCK_MODEL_ID is not configured."
            )

        messages = [
            {
                "role": "user",
                "content": [
                    {
                        "text": prompt,
                    }
                ],
            }
        ]

        request = {
            "modelId": self.client.model_id,
            "messages": messages,
            "inferenceConfig": {
                "maxTokens": self.max_tokens,
                "temperature": self.temperature,
            },
        }

        if system_prompt:
            request["system"] = [
                {
                    "text": system_prompt,
                }
            ]

        try:
            response = self.client.runtime_client.converse(**request)

        except (BotoCoreError, ClientError) as exc:
            raise AIInvocationError(
                "AWS Bedrock model invocation failed."
            ) from exc

        return self._extract_response_text(response)

    def _extract_response_text(self, response: dict) -> str:
        try:
            content = response["output"]["message"]["content"]

            text_parts = [
                item["text"]
                for item in content
                if "text" in item
            ]

            text = "\n".join(text_parts).strip()

        except (KeyError, TypeError) as exc:
            raise AIResponseError(
                "AWS Bedrock returned an invalid response."
            ) from exc

        if not text:
            raise AIResponseError(
                "AWS Bedrock returned an empty response."
            )

        return text

    def analyse_food_label(
        self,
        label_text: str,
        country_code: str = "AU",
        regulatory_context: str | None = None,
    ) -> str:
        if not label_text or not label_text.strip():
            raise AIServiceError(
                "Food label text is required for AI analysis."
            )

        prompt = self.build_compliance_prompt(
            label_text=label_text,
            country_code=country_code,
            regulatory_context=regulatory_context,
        )

        system_prompt = (
            "You are a food labelling compliance assistant. "
            "Analyse supplied information carefully and do not invent "
            "regulatory requirements that are not present in the "
            "provided context."
        )

        return self.invoke_model(
            prompt=prompt,
            system_prompt=system_prompt,
        )