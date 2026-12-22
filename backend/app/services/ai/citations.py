"""
Turns retrieved metadata into `Citation`, and nothing else. This is where the
"no invented references" guarantee lives: a citation is built from stored
chunk metadata only, never from anything a model wrote.
"""
from __future__ import annotations

from app.schemas.integration import Citation

from .types import RetrievedChunk


def to_citation(
    chunk: RetrievedChunk,
    score: float | None = None,
    default_jurisdiction: str = "",
) -> Citation | None:
    """None if `chunk.container` is missing: there is no citation to make
    without knowing which Standard or Schedule the text came from, so the
    hit is skipped rather than emitting a `Citation` with an empty
    `standard`.

    `clause` is None for every Schedule citation - the common case, not an
    edge case - since Schedule rows in the Code carry no clause number.
    """
    if not chunk.container:
        return None
    return Citation(
        jurisdiction=chunk.jurisdiction or default_jurisdiction,
        standard=chunk.container,
        clause=chunk.section,
        section_title=chunk.section_title,
        page_start=chunk.page_start,
        page_end=chunk.page_end,
        document_version=chunk.document_version,
        relevance_score=score,
    )


def dedupe(citations: list[Citation]) -> list[Citation]:
    """A chunk retrieved twice (e.g. for two different fields or claims)
    should only be cited once."""
    seen = set()
    deduped = []
    for c in citations:
        key = (c.standard, c.clause, c.page_start, c.page_end)
        if key not in seen:
            seen.add(key)
            deduped.append(c)
    return deduped
