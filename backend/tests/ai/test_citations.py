"""Tests for app.services.ai.citations: the "no invented references" boundary."""
from app.services.ai.citations import dedupe, to_citation
from app.services.ai.types import RetrievedChunk


def test_null_section_produces_citation_with_none_clause():
    """A Schedule row has no section number. This is the common case for a
    Schedule citation, not an edge case, and must not be treated as missing
    data: `standard` is still populated from `container`."""
    chunk = RetrievedChunk(
        text="Schedule text.",
        jurisdiction="FSANZ",
        container="Schedule 15",
        section=None,
        section_title=None,
        page_start=422,
        page_end=426,
        document_version="March 2025 compilation",
    )
    citation = to_citation(chunk, score=0.8)
    assert citation is not None
    assert citation.standard == "Schedule 15"
    assert citation.clause is None
    assert citation.page_start == 422
    assert citation.page_end == 426
    assert citation.relevance_score == 0.8


def test_missing_container_produces_no_citation():
    chunk = RetrievedChunk(text="Orphan text with no provenance.", container=None)
    assert to_citation(chunk) is None


def test_missing_jurisdiction_falls_back_to_default():
    chunk = RetrievedChunk(text="Text.", container="Standard 1.2.4", jurisdiction=None)
    citation = to_citation(chunk, default_jurisdiction="FSANZ")
    assert citation is not None
    assert citation.jurisdiction == "FSANZ"


def test_dedupe_collapses_same_standard_clause_and_pages():
    chunk = RetrievedChunk(
        text="Same chunk retrieved twice.",
        container="Standard 1.2.4",
        section="1.2.4-7",
        page_start=10,
        page_end=11,
    )
    citations = [to_citation(chunk), to_citation(chunk)]
    deduped = dedupe([c for c in citations if c is not None])
    assert len(deduped) == 1


def test_dedupe_keeps_distinct_clauses():
    a = RetrievedChunk(text="a", container="Standard 1.2.4", section="1.2.4-7")
    b = RetrievedChunk(text="b", container="Standard 1.2.4", section="1.2.4-8")
    deduped = dedupe([to_citation(a), to_citation(b)])
    assert len(deduped) == 2
