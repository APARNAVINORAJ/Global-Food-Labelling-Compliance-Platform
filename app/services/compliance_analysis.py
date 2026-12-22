import json

from pydantic import ValidationError

from app.schemas.compliance_analysis import (
    ComplianceAnalysisResult,
    ComplianceSource,
)
from app.services.ai_service import (
    AIServiceError,
    BedrockAIService,
)
from app.services.semantic_retrieval import (
    SemanticRetrievalError,
    SemanticRetrievalService,
)


class ComplianceAnalysisError(Exception):
    """Raised when food label compliance analysis fails."""


class ComplianceAnalysisResponseError(ComplianceAnalysisError):
    """Raised when the AI returns an invalid compliance response."""


class ComplianceAnalysisService:
    """Coordinates regulatory retrieval and AI compliance analysis."""

    def __init__(
        self,
        ai_service: BedrockAIService | None = None,
        retrieval_service: SemanticRetrievalService | None = None,
    ):
        self.ai_service = ai_service
        self.retrieval_service = retrieval_service

    def _build_regulatory_context(
        self,
        regulations: list[dict],
    ) -> str:
        context_parts = []

        for index, regulation in enumerate(
            regulations,
            start=1,
        ):
            text = regulation.get("text")

            if not text:
                continue

            document_name = regulation.get(
                "document_name",
                "Unknown document",
            )

            context_parts.append(
                f"[Source {index}: {document_name}]\n{text}"
            )

        return "\n\n".join(context_parts)

    def _build_analysis_prompt(
        self,
        label_text: str,
        country_code: str,
        regulatory_context: str,
    ) -> str:
        return (
            "Analyse the following food label for regulatory "
            f"compliance in {country_code}.\n\n"
            "Food label:\n"
            f"{label_text.strip()}\n\n"
            "Relevant regulatory information:\n"
            f"{regulatory_context}\n\n"
            "Return ONLY valid JSON using exactly this structure:\n"
            "{\n"
            '  "status": "COMPLIANT | NON_COMPLIANT | REVIEW_REQUIRED",\n'
            '  "summary": "short explanation",\n'
            '  "issues": [\n'
            "    {\n"
            '      "field": "affected label field or null",\n'
            '      "issue": "description of the issue",\n'
            '      "severity": "low | medium | high",\n'
            '      "regulation": "relevant requirement or null",\n'
            '      "recommendation": "recommended correction or null"\n'
            "    }\n"
            "  ]\n"
            "}\n\n"
            "Do not invent regulatory requirements. "
            "Base the analysis only on the supplied label "
            "and regulatory information."
        )

    @staticmethod
    def _extract_json(response_text: str) -> dict:
        cleaned = response_text.strip()

        if cleaned.startswith("```"):
            lines = cleaned.splitlines()

            if lines:
                lines = lines[1:]

            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]

            cleaned = "\n".join(lines).strip()

            if cleaned.lower().startswith("json"):
                cleaned = cleaned[4:].strip()

        try:
            result = json.loads(cleaned)

        except json.JSONDecodeError as exc:
            raise ComplianceAnalysisResponseError(
                "AI returned an invalid JSON compliance response."
            ) from exc

        if not isinstance(result, dict):
            raise ComplianceAnalysisResponseError(
                "AI compliance response must be a JSON object."
            )

        return result

    def analyse(
        self,
        label_text: str,
        country_code: str = "AU",
        top_k: int = 5,
    ) -> ComplianceAnalysisResult:
        if not label_text or not label_text.strip():
            raise ComplianceAnalysisError(
                "Food label text is required."
            )

        if self.retrieval_service is None:
            raise ComplianceAnalysisError(
                "Semantic retrieval service is not configured."
            )

        if self.ai_service is None:
            raise ComplianceAnalysisError(
                "AI service is not configured."
            )

        try:
            regulations = self.retrieval_service.search(
                query=label_text,
                jurisdiction=country_code,
                top_k=top_k,
            )

        except SemanticRetrievalError as exc:
            raise ComplianceAnalysisError(
                "Unable to retrieve relevant regulations."
            ) from exc

        if not regulations:
            raise ComplianceAnalysisError(
                "No relevant regulatory information was found."
            )

        regulatory_context = self._build_regulatory_context(
            regulations
        )

        prompt = self._build_analysis_prompt(
            label_text=label_text,
            country_code=country_code,
            regulatory_context=regulatory_context,
        )

        system_prompt = (
            "You are a food labelling compliance assistant. "
            "Use only the regulatory evidence supplied to you. "
            "Return valid JSON only."
        )

        try:
            response_text = self.ai_service.invoke_model(
                prompt=prompt,
                system_prompt=system_prompt,
            )

        except AIServiceError as exc:
            raise ComplianceAnalysisError(
                "AI compliance analysis failed."
            ) from exc

        response_data = self._extract_json(
            response_text
        )

        sources = [
            ComplianceSource(
                document_name=regulation.get(
                    "document_name",
                    "Unknown document",
                ),
                document_type=regulation.get(
                    "document_type"
                ),
                source_key=regulation.get(
                    "source_key"
                ),
                chunk_index=regulation.get(
                    "chunk_index"
                ),
                relevance_score=regulation.get(
                    "score"
                ),
            )
            for regulation in regulations
        ]

        response_data["sources"] = sources

        try:
            return ComplianceAnalysisResult.model_validate(
                response_data
            )

        except ValidationError as exc:
            raise ComplianceAnalysisResponseError(
                "AI returned an invalid compliance result."
            ) from exc
