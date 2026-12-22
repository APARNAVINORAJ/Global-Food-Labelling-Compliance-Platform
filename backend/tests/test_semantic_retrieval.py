from types import SimpleNamespace

import pytest

from app.services.regulatory_processing import (
    RegulatoryChunk,
    RegulatoryProcessingError,
    RegulatoryProcessingService,
)
from app.services.embedding_service import EmbeddingServiceError
from app.services.semantic_retrieval import (
    SemanticRetrievalError,
    SemanticRetrievalService,
)


class FakeEmbeddingService:
    def generate_embedding(self, text):
        return [0.1, 0.2, 0.3]


class FakeIndex:
    def __init__(self):
        self.upserted_vectors = []
        self.upsert_calls = []
        self.upsert_failures_remaining = 0
        self.last_query = None

    def upsert(self, vectors, namespace):
        if self.upsert_failures_remaining:
            self.upsert_failures_remaining -= 1
            raise RuntimeError("temporary Pinecone failure")
        self.upsert_calls.append(list(vectors))
        self.upserted_vectors.extend(vectors)
        self.namespace = namespace

    def query(
        self,
        vector,
        top_k,
        include_metadata,
        namespace,
        filter,
    ):
        self.last_query = {
            "vector": vector,
            "top_k": top_k,
            "include_metadata": include_metadata,
            "namespace": namespace,
            "filter": filter,
        }

        return SimpleNamespace(
            matches=[
                SimpleNamespace(
                    id="chunk-1",
                    score=0.95,
                    metadata={
                        "text": "Food labels must declare allergens.",
                        "country_code": "AU",
                        "document_name": "standard.pdf",
                        "document_type": "standards",
                        "source_key": (
                            "regulations/australia/"
                            "standards/standard.pdf"
                        ),
                        "chunk_index": 0,
                        "jurisdiction": "FSANZ",
                        "container": "Standard 1.2.3",
                        "section": "1.2.3-4",
                        "section_title": "Mandatory declarations",
                        "page_start": 20,
                        "page_end": 21,
                        "document_version": "March 2025 compilation",
                    },
                )
            ]
        )


class FakePineconeClient:
    def __init__(self):
        self.index = FakeIndex()

    def Index(self, name):
        self.index_name = name
        return self.index


def test_clean_and_split_regulatory_text():
    service = RegulatoryProcessingService(
        chunk_size=50,
        chunk_overlap=10,
    )

    text = (
        "Section one contains regulatory information. "
        "Section two contains additional requirements."
    )

    chunks = service.split_text(text)

    assert len(chunks) >= 2
    assert all(chunk.strip() for chunk in chunks)


def test_empty_regulatory_text_raises_error():
    service = RegulatoryProcessingService()

    with pytest.raises(RegulatoryProcessingError):
        service.clean_text("   ")


def test_create_chunks_includes_metadata():
    service = RegulatoryProcessingService(
        chunk_size=100,
        chunk_overlap=20,
    )

    chunks = service.create_chunks(
        text="Food labels must clearly identify allergens.",
        country_code="au",
        document_name="standard.pdf",
        document_type="standards",
        source_key=(
            "regulations/australia/standards/"
            "standard.pdf"
        ),
        jurisdiction="fsanz",
        container="Standard 1.2.3",
        section="1.2.3-4",
        section_title="Mandatory declarations",
        page_start=20,
        page_end=21,
        document_version="March 2025 compilation",
    )

    assert len(chunks) == 1
    assert chunks[0].country_code == "AU"
    assert chunks[0].document_name == "standard.pdf"
    assert chunks[0].chunk_index == 0
    assert chunks[0].jurisdiction == "FSANZ"
    metadata = chunks[0].to_metadata()
    assert metadata["container"] == "Standard 1.2.3"
    assert metadata["section"] == "1.2.3-4"
    assert metadata["page_start"] == 20


def test_chunk_metadata_omits_null_values():
    chunk = RegulatoryChunk(
        chunk_id="chunk-1",
        text="Food labels must declare allergens.",
        country_code="AU",
        document_name="standard.pdf",
        document_type="standards",
        source_key="regulations/standard.pdf",
        chunk_index=0,
    )

    metadata = chunk.to_metadata()

    assert "jurisdiction" not in metadata
    assert "section" not in metadata


def test_index_chunks():
    pinecone_client = FakePineconeClient()

    service = SemanticRetrievalService(
        pinecone_client=pinecone_client,
        embedding_service=FakeEmbeddingService(),
        index_name="test-index",
        namespace="test",
    )

    processor = RegulatoryProcessingService()

    chunks = processor.create_chunks(
        text="Food labels must declare allergens.",
        country_code="AU",
        document_name="standard.pdf",
        document_type="standards",
        source_key="regulations/australia/standard.pdf",
        jurisdiction="FSANZ",
    )

    count = service.index_chunks(chunks)

    assert count == 1
    assert len(
        pinecone_client.index.upserted_vectors
    ) == 1


def test_index_chunks_requires_jurisdiction():
    pinecone_client = FakePineconeClient()
    service = SemanticRetrievalService(
        pinecone_client=pinecone_client,
        embedding_service=FakeEmbeddingService(),
        index_name="test-index",
        namespace="test",
    )
    chunk = RegulatoryChunk(
        chunk_id="legacy-chunk",
        text="Regulatory text",
        country_code="AU",
        document_name="standard.pdf",
        document_type="standards",
        source_key="regulations/standard.pdf",
        chunk_index=0,
    )

    with pytest.raises(
        SemanticRetrievalError,
        match="must include a jurisdiction",
    ):
        service.index_chunks([chunk])


def test_semantic_search_filters_by_jurisdiction_and_returns_provenance():
    pinecone_client = FakePineconeClient()

    service = SemanticRetrievalService(
        pinecone_client=pinecone_client,
        embedding_service=FakeEmbeddingService(),
        index_name="test-index",
        namespace="test",
    )

    results = service.search(
        query="allergen declaration",
        jurisdiction="fsanz",
        top_k=5,
    )

    assert len(results) == 1
    assert results[0]["country_code"] == "AU"
    assert results[0]["score"] == 0.95
    assert results[0]["container"] == "Standard 1.2.3"
    assert results[0]["section"] == "1.2.3-4"
    assert results[0]["page_start"] == 20

    assert (
        pinecone_client.index.last_query[
            "filter"
        ]["jurisdiction"]["$eq"]
        == "FSANZ"
    )


def test_empty_search_query_raises_error():
    pinecone_client = FakePineconeClient()

    service = SemanticRetrievalService(
        pinecone_client=pinecone_client,
        embedding_service=FakeEmbeddingService(),
        index_name="test-index",
        namespace="test",
    )

    with pytest.raises(SemanticRetrievalError):
        service.search(
            query="",
            jurisdiction="FSANZ",
        )


def test_index_chunks_batches_and_reports_resumable_offsets():
    pinecone_client = FakePineconeClient()
    completed_offsets = []
    service = SemanticRetrievalService(
        pinecone_client=pinecone_client,
        embedding_service=FakeEmbeddingService(),
        index_name="test-index",
        namespace="test",
        sleep=lambda _: None,
    )
    chunks = [
        RegulatoryChunk(
            chunk_id=f"chunk-{index}",
            text=f"Regulatory text {index}",
            country_code="AU",
            document_name="standard.pdf",
            document_type="standards",
            source_key="regulations/standard.pdf",
            chunk_index=index,
            jurisdiction="FSANZ",
        )
        for index in range(7)
    ]

    count = service.index_chunks(
        chunks,
        batch_size=2,
        start_at=2,
        on_batch_complete=completed_offsets.append,
    )

    assert count == 5
    assert [len(batch) for batch in pinecone_client.index.upsert_calls] == [2, 2, 1]
    assert completed_offsets == [4, 6, 7]
    assert pinecone_client.index.upserted_vectors[0]["id"] == "chunk-2"


def test_index_chunks_retries_embedding_and_upsert_failures():
    class FlakyEmbeddingService:
        def __init__(self):
            self.calls = 0

        def generate_embedding(self, text):
            self.calls += 1
            if self.calls == 1:
                raise EmbeddingServiceError("throttled")
            return [0.1, 0.2, 0.3]

    pinecone_client = FakePineconeClient()
    pinecone_client.index.upsert_failures_remaining = 1
    embedding_service = FlakyEmbeddingService()
    delays = []
    service = SemanticRetrievalService(
        pinecone_client=pinecone_client,
        embedding_service=embedding_service,
        index_name="test-index",
        namespace="test",
        sleep=delays.append,
    )
    chunk = RegulatoryChunk(
        chunk_id="chunk-1",
        text="Regulatory text",
        country_code="AU",
        document_name="standard.pdf",
        document_type="standards",
        source_key="regulations/standard.pdf",
        chunk_index=0,
        jurisdiction="FSANZ",
    )

    assert service.index_chunks([chunk], retry_delay_seconds=0.25) == 1
    assert embedding_service.calls == 2
    assert delays == [0.25, 0.25]


def test_search_many_fuses_query_rankings_and_adds_ordered_neighbors():
    pinecone_client = FakePineconeClient()
    service = SemanticRetrievalService(
        pinecone_client=pinecone_client,
        embedding_service=FakeEmbeddingService(),
        index_name="test-index",
        namespace="test",
    )
    result_by_query = {
        "original": [
            {"id": "doc-10", "score": 0.9, "chunk_index": 10, "source_key": "doc"},
            {"id": "doc-20", "score": 0.8, "chunk_index": 20, "source_key": "doc"},
        ],
        "table": [
            {"id": "doc-20", "score": 0.7, "chunk_index": 20, "source_key": "doc"},
            {"id": "doc-30", "score": 0.95, "chunk_index": 30, "source_key": "doc"},
        ],
    }
    service.search = lambda query, jurisdiction, top_k: result_by_query[query]
    pinecone_client.index.fetch = lambda ids, namespace: SimpleNamespace(
        vectors={
            "doc-19": SimpleNamespace(metadata={
                "text": "preceding table row",
                "source_key": "doc",
                "chunk_index": 19,
                "jurisdiction": "FSANZ",
            }),
            "doc-21": SimpleNamespace(metadata={
                "text": "following table row",
                "source_key": "doc",
                "chunk_index": 21,
                "jurisdiction": "FSANZ",
            }),
        }
    )

    results = service.search_many(
        ["original", "table"],
        jurisdiction="FSANZ",
        top_k=1,
        neighbor_radius=1,
    )

    assert [result["id"] for result in results] == ["doc-19", "doc-20", "doc-21"]


def test_search_many_deduplicates_equivalent_queries():
    pinecone_client = FakePineconeClient()
    service = SemanticRetrievalService(
        pinecone_client=pinecone_client,
        embedding_service=FakeEmbeddingService(),
        index_name="test-index",
        namespace="test",
    )
    calls = []

    def fake_search(query, jurisdiction, top_k):
        calls.append(query)
        return []

    service.search = fake_search

    assert service.search_many(
        ["same query", "same query", "  same query  "],
        jurisdiction="FSANZ",
    ) == []
    assert calls == ["same query"]
