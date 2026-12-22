"""Tests for app.services.ai.retriever.PineconeRetriever. No Pinecone
credentials needed: the underlying retrieval service is a fake."""
import pytest

from app.services.ai.retriever import PineconeRetriever
from app.services.integration_errors import IntegrationRetrievalUnavailableError
from app.services.semantic_retrieval import SemanticRetrievalError


class FakeRetrievalService:
    def __init__(self, results=None, error=None):
        self._results = results or []
        self._error = error
        self.last_call = None

    def search(self, query, jurisdiction, top_k=5):
        self.last_call = (query, jurisdiction, top_k)
        if self._error:
            raise self._error
        return self._results


def test_search_maps_full_result_dict_to_hit():
    service = FakeRetrievalService(results=[{
        "id": "chunk-1",
        "score": 0.87,
        "text": "Some regulatory text.",
        "jurisdiction": "FSANZ",
        "container": "Standard 1.2.4",
        "section": "1.2.4-7",
        "section_title": "Mandatory declarations",
        "page_start": 10,
        "page_end": 11,
        "document_version": "March 2025 compilation",
        "document_name": "food_standards_code.pdf",
        "chunk_index": 42,
    }])
    retriever = PineconeRetriever(service)

    hits = retriever.search("allergens?", jurisdiction="FSANZ", k=5)

    assert len(hits) == 1
    hit = hits[0]
    assert hit.score == 0.87
    assert hit.chunk.text == "Some regulatory text."
    assert hit.chunk.container == "Standard 1.2.4"
    assert hit.chunk.section == "1.2.4-7"
    assert hit.chunk.page_start == 10
    assert hit.chunk.chunk_index == 42
    assert service.last_call == ("allergens?", "FSANZ", 5)


def test_search_with_missing_provenance_keys_becomes_valid_hit():
    """A retrieval dict missing every provenance key (an older vector, say)
    must still become a Hit, with those fields simply None."""
    service = FakeRetrievalService(results=[{
        "id": "chunk-2",
        "score": 0.5,
        "text": "Bare text with no provenance.",
    }])
    retriever = PineconeRetriever(service)

    hits = retriever.search("a question", jurisdiction="FSANZ", k=3)

    assert len(hits) == 1
    chunk = hits[0].chunk
    assert chunk.text == "Bare text with no provenance."
    assert chunk.container is None
    assert chunk.section is None
    assert chunk.jurisdiction is None
    assert chunk.page_start is None


def test_search_translates_retrieval_error():
    service = FakeRetrievalService(error=SemanticRetrievalError("Pinecone is down."))
    retriever = PineconeRetriever(service)

    with pytest.raises(IntegrationRetrievalUnavailableError):
        retriever.search("a question", jurisdiction="FSANZ", k=3)


def test_search_with_no_results_returns_empty_list():
    retriever = PineconeRetriever(FakeRetrievalService(results=[]))
    assert retriever.search("a question", jurisdiction="FSANZ", k=3) == []
