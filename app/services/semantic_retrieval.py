import time
from collections.abc import Callable
from pathlib import PurePosixPath

from pinecone import Pinecone

from app.core.config import (
    get_pinecone_api_key,
    get_pinecone_index_name,
    get_pinecone_namespace,
)
from app.services.embedding_service import (
    BedrockEmbeddingService,
    EmbeddingServiceError,
)
from app.services.regulatory_processing import RegulatoryChunk


class SemanticRetrievalError(Exception):
    """Raised when semantic retrieval fails."""


class SemanticRetrievalService:
    """Indexes and retrieves regulatory chunks using Pinecone."""

    def __init__(
        self,
        pinecone_client=None,
        embedding_service=None,
        index_name: str | None = None,
        namespace: str | None = None,
        sleep: Callable[[float], None] | None = None,
    ):
        api_key = get_pinecone_api_key()

        if pinecone_client is None:
            if not api_key:
                raise SemanticRetrievalError(
                    "Pinecone API key is not configured."
                )

            pinecone_client = Pinecone(
                api_key=api_key,
            )

        self.pinecone = pinecone_client
        self.index_name = (
            index_name or get_pinecone_index_name()
        )
        self.namespace = (
            namespace or get_pinecone_namespace()
        )

        self.embedding_service = (
            embedding_service or BedrockEmbeddingService()
        )
        self.sleep = sleep or time.sleep

        self.index = self.pinecone.Index(
            self.index_name
        )

    def index_chunks(
        self,
        chunks: list[RegulatoryChunk],
        batch_size: int = 100,
        start_at: int = 0,
        max_retries: int = 3,
        retry_delay_seconds: float = 1.0,
        on_batch_complete: Callable[[int], None] | None = None,
    ) -> int:
        if not chunks:
            return 0

        if batch_size <= 0 or batch_size > 100:
            raise SemanticRetrievalError(
                "batch_size must be between 1 and 100."
            )
        if start_at < 0 or start_at > len(chunks):
            raise SemanticRetrievalError(
                "start_at must identify a valid chunk offset."
            )
        if max_retries < 0:
            raise SemanticRetrievalError(
                "max_retries cannot be negative."
            )
        if retry_delay_seconds < 0:
            raise SemanticRetrievalError(
                "retry_delay_seconds cannot be negative."
            )
        missing_jurisdiction = [
            chunk.chunk_id
            for chunk in chunks[start_at:]
            if not chunk.jurisdiction
        ]
        if missing_jurisdiction:
            raise SemanticRetrievalError(
                "Every newly indexed chunk must include a jurisdiction."
            )

        indexed = 0
        for batch_start in range(start_at, len(chunks), batch_size):
            batch_end = min(batch_start + batch_size, len(chunks))
            vectors = []
            for chunk in chunks[batch_start:batch_end]:
                embedding = self._embedding_with_retry(
                    chunk.text,
                    max_retries=max_retries,
                    retry_delay_seconds=retry_delay_seconds,
                )
                vectors.append(
                    {
                        "id": chunk.chunk_id,
                        "values": embedding,
                        "metadata": chunk.to_metadata(),
                    }
                )

            self._upsert_with_retry(
                vectors,
                max_retries=max_retries,
                retry_delay_seconds=retry_delay_seconds,
            )
            indexed += len(vectors)
            if on_batch_complete is not None:
                on_batch_complete(batch_end)

        return indexed

    def _embedding_with_retry(
        self,
        text: str,
        max_retries: int,
        retry_delay_seconds: float,
    ) -> list[float]:
        for attempt in range(max_retries + 1):
            try:
                return self.embedding_service.generate_embedding(text)
            except EmbeddingServiceError as exc:
                if attempt == max_retries:
                    raise SemanticRetrievalError(
                        "Unable to generate an embedding while indexing."
                    ) from exc
                self.sleep(retry_delay_seconds * (2 ** attempt))

        raise SemanticRetrievalError(
            "Unable to generate an embedding while indexing."
        )

    def _upsert_with_retry(
        self,
        vectors: list[dict],
        max_retries: int,
        retry_delay_seconds: float,
    ) -> None:
        for attempt in range(max_retries + 1):
            try:
                self.index.upsert(
                    vectors=vectors,
                    namespace=self.namespace,
                )
                return
            except Exception as exc:
                if attempt == max_retries:
                    raise SemanticRetrievalError(
                        "Unable to index regulatory chunks."
                    ) from exc
                self.sleep(retry_delay_seconds * (2 ** attempt))

    def search(
        self,
        query: str,
        jurisdiction: str,
        top_k: int = 5,
    ) -> list[dict]:
        if not query or not query.strip():
            raise SemanticRetrievalError(
                "A search query is required."
            )

        if top_k <= 0:
            raise SemanticRetrievalError(
                "top_k must be greater than zero."
            )

        if not jurisdiction or not jurisdiction.strip():
            raise SemanticRetrievalError(
                "A jurisdiction is required."
            )

        try:
            query_embedding = self.embedding_service.generate_embedding(
                query.strip()
            )
        except EmbeddingServiceError as exc:
            raise SemanticRetrievalError(
                "Unable to generate the query embedding."
            ) from exc

        try:
            response = self.index.query(
                vector=query_embedding,
                top_k=top_k,
                include_metadata=True,
                namespace=self.namespace,
                filter={
                    "jurisdiction": {
                        "$eq": jurisdiction.strip().upper()
                    }
                },
            )

            matches = getattr(
                response,
                "matches",
                [],
            )

            results = []

            for match in matches:
                metadata = getattr(
                    match,
                    "metadata",
                    {},
                ) or {}

                results.append(
                    {
                        "id": getattr(
                            match,
                            "id",
                            None,
                        ),
                        "score": getattr(
                            match,
                            "score",
                            None,
                        ),
                        "text": metadata.get("text"),
                        "country_code": metadata.get(
                            "country_code"
                        ),
                        "document_name": metadata.get(
                            "document_name"
                        ),
                        "document_type": metadata.get(
                            "document_type"
                        ),
                        "source_key": metadata.get(
                            "source_key"
                        ),
                        "chunk_index": metadata.get(
                            "chunk_index"
                        ),
                        "jurisdiction": metadata.get(
                            "jurisdiction"
                        ),
                        "container": metadata.get(
                            "container"
                        ),
                        "section": metadata.get(
                            "section"
                        ),
                        "section_title": metadata.get(
                            "section_title"
                        ),
                        "page_start": metadata.get(
                            "page_start"
                        ),
                        "page_end": metadata.get(
                            "page_end"
                        ),
                        "document_version": metadata.get(
                            "document_version"
                        ),
                    }
                )

            return results

        except Exception as exc:
            raise SemanticRetrievalError(
                "Unable to retrieve relevant regulations."
            ) from exc

    def search_many(
        self,
        queries: list[str],
        jurisdiction: str,
        top_k: int = 5,
        candidates_per_query: int | None = None,
        neighbor_radius: int = 2,
    ) -> list[dict]:
        """Retrieve and fuse several views of one question.

        Reciprocal-rank fusion avoids comparing similarity scores produced by
        different query embeddings. Adjacent chunks are then fetched by their
        deterministic ids so tables, definitions and rules split at chunk
        boundaries reach the answer model as continuous source material.
        """
        cleaned_queries = list(dict.fromkeys(
            query.strip() for query in queries if query and query.strip()
        ))
        if not cleaned_queries:
            raise SemanticRetrievalError("At least one search query is required.")
        if top_k <= 0:
            raise SemanticRetrievalError("top_k must be greater than zero.")
        if neighbor_radius < 0:
            raise SemanticRetrievalError("neighbor_radius cannot be negative.")

        candidate_count = candidates_per_query or max(10, top_k * 3)
        fused: dict[str, dict] = {}
        for query in cleaned_queries:
            for rank, result in enumerate(
                self.search(query, jurisdiction, candidate_count), start=1
            ):
                result_id = result.get("id")
                if not result_id:
                    continue
                entry = fused.setdefault(
                    result_id,
                    {"result": result, "rrf": 0.0, "best_score": None},
                )
                entry["rrf"] += 1.0 / (60 + rank)
                score = result.get("score")
                if score is not None and (
                    entry["best_score"] is None or score > entry["best_score"]
                ):
                    entry["best_score"] = score

        ranked = sorted(
            fused.values(),
            key=lambda item: (item["rrf"], item["best_score"] or 0.0),
            reverse=True,
        )
        seeds = [item["result"] for item in ranked[:top_k]]
        return self._with_neighboring_chunks(seeds, neighbor_radius)

    def _with_neighboring_chunks(
        self,
        seeds: list[dict],
        neighbor_radius: int,
    ) -> list[dict]:
        if not seeds or neighbor_radius == 0:
            return seeds

        requested_ids: set[str] = set()
        seed_by_id = {seed.get("id"): seed for seed in seeds if seed.get("id")}
        for seed_id in seed_by_id:
            prefix, separator, raw_index = seed_id.rpartition("-")
            if not separator or not raw_index.isdigit():
                continue
            index = int(raw_index)
            for adjacent_index in range(
                max(0, index - neighbor_radius), index + neighbor_radius + 1
            ):
                requested_ids.add(f"{prefix}-{adjacent_index}")

        if not requested_ids:
            return seeds

        try:
            response = self.index.fetch(
                ids=sorted(requested_ids),
                namespace=self.namespace,
            )
            vectors = getattr(response, "vectors", {}) or {}
        except Exception as exc:
            raise SemanticRetrievalError(
                "Unable to retrieve neighboring regulation chunks."
            ) from exc

        expanded: dict[str, dict] = dict(seed_by_id)
        for vector_id, vector in vectors.items():
            if vector_id in expanded:
                continue
            metadata = getattr(vector, "metadata", {}) or {}
            expanded[vector_id] = self._result_from_metadata(
                vector_id, metadata, score=None
            )

        def source_order(result: dict) -> tuple[str, int, str]:
            source = result.get("source_key") or result.get("document_name") or ""
            chunk_index = result.get("chunk_index")
            return (
                str(PurePosixPath(source)),
                chunk_index if isinstance(chunk_index, int) else 2**31,
                result.get("id") or "",
            )

        return sorted(expanded.values(), key=source_order)

    @staticmethod
    def _result_from_metadata(
        result_id: str | None,
        metadata: dict,
        score: float | None,
    ) -> dict:
        return {
            "id": result_id,
            "score": score,
            "text": metadata.get("text"),
            "country_code": metadata.get("country_code"),
            "document_name": metadata.get("document_name"),
            "document_type": metadata.get("document_type"),
            "source_key": metadata.get("source_key"),
            "chunk_index": metadata.get("chunk_index"),
            "jurisdiction": metadata.get("jurisdiction"),
            "container": metadata.get("container"),
            "section": metadata.get("section"),
            "section_title": metadata.get("section_title"),
            "page_start": metadata.get("page_start"),
            "page_end": metadata.get("page_end"),
            "document_version": metadata.get("document_version"),
        }
