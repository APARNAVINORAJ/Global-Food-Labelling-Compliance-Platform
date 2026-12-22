"""
Shapes retrieval hands to the checkers.

`SemanticRetrievalService.search` returns plain dicts drawn from Pinecone
metadata, and any provenance field can be missing: older vectors, a
differently sourced document, or a chunk from a Schedule row that never had a
`section` to begin with. Every field but `text` is therefore optional, unlike
the old local-store `Chunk`, which required them all.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class RetrievedChunk:
    text: str
    jurisdiction: str | None = None
    container: str | None = None        # "Standard 1.2.4" or "Schedule 15"
    section: str | None = None          # "1.2.4-7". None for every Schedule
    section_title: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    document_version: str | None = None
    document_name: str | None = None
    chunk_index: int | None = None


@dataclass
class Hit:
    chunk: RetrievedChunk
    score: float | None = None
