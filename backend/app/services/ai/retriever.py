"""
Adapts SemanticRetrievalService to what the checkers expect: a `.search(...)`
call returning a list of `Hit`, not a list of dicts.
"""
from __future__ import annotations

from app.services.integration_errors import IntegrationRetrievalUnavailableError
from app.services.semantic_retrieval import SemanticRetrievalError

from .types import Hit, RetrievedChunk


def _to_hit(result: dict) -> Hit:
    chunk = RetrievedChunk(
        text=result.get("text") or "",
        jurisdiction=result.get("jurisdiction"),
        container=result.get("container"),
        section=result.get("section"),
        section_title=result.get("section_title"),
        page_start=result.get("page_start"),
        page_end=result.get("page_end"),
        document_version=result.get("document_version"),
        document_name=result.get("document_name"),
        chunk_index=result.get("chunk_index"),
    )
    return Hit(chunk=chunk, score=result.get("score"))


class PineconeRetriever:
    """Presents SemanticRetrievalService as what the checkers expect."""

    def __init__(self, retrieval_service) -> None:
        self.retrieval_service = retrieval_service

    def search(self, question: str, jurisdiction: str = "FSANZ", k: int = 5) -> list[Hit]:
        try:
            results = self.retrieval_service.search(question, jurisdiction=jurisdiction, top_k=k)
        except SemanticRetrievalError as exc:
            raise IntegrationRetrievalUnavailableError(str(exc)) from exc
        return [_to_hit(result) for result in results]

    def search_many(
        self,
        queries: list[str],
        jurisdiction: str = "FSANZ",
        k: int = 5,
    ) -> list[Hit]:
        try:
            results = self.retrieval_service.search_many(
                queries,
                jurisdiction=jurisdiction,
                top_k=k,
            )
        except SemanticRetrievalError as exc:
            raise IntegrationRetrievalUnavailableError(str(exc)) from exc
        return [_to_hit(result) for result in results]
