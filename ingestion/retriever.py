"""
Retrieval over the indexed regulation.

    python retriever.py "Can I add potassium sorbate to a fruit juice?"

Citations come from chunk metadata, never from a language model.
"""
from __future__ import annotations

import re
import sys

import numpy as np

from embedder import Embedder
from llm import LLM
from store import Chunk, Hit, LocalVectorStore, VectorStore

# The Code writes section numbers with an em dash. Different pdftotext builds
# render that dash differently, and cross references in body text use en dash
# and plain hyphen too. Accept all three.
DASH = r'[-–—]'
_DASH_RE = re.compile(DASH)

# One combined pattern, alternatives tried in order at each position, so a
# clause reference like "1.2.4-5" is matched whole rather than partially by
# the bare "Standard 1.2.1" alternative.
_REFERENCE_RE = re.compile(
    r'(?P<clause>\d+\.\d+\.\d+' + DASH + r'\d+)'
    r'|\bS(?P<sched_clause>\d+)' + DASH + r'\d+\b'
    r'|\bStandard\s+(?P<standard>\d+\.\d+\.\d+)(?!' + DASH + r'\d)'
    r'|\bSchedule\s+(?P<schedule>\d+)\b'
)

MAX_REFERENCES = 6


def extract_references(text: str) -> list[tuple[str, str]]:
    """Find cross references to other sections or schedules in chunk text.

    Returns (kind, value) pairs, kind being "section" or "schedule",
    deduplicated with first-seen order preserved. Every separator variant
    (em dash, en dash, hyphen) is normalised to a plain hyphen in the value.
    """
    seen: set[tuple[str, str]] = set()
    refs: list[tuple[str, str]] = []
    for m in _REFERENCE_RE.finditer(text):
        if m.group("clause"):
            pair = ("section", _DASH_RE.sub("-", m.group("clause")))
        elif m.group("sched_clause"):
            pair = ("schedule", m.group("sched_clause"))
        elif m.group("standard"):
            pair = ("section", m.group("standard"))
        else:
            pair = ("schedule", m.group("schedule"))
        if pair not in seen:
            seen.add(pair)
            refs.append(pair)
    return refs


def rewrite_query(question: str, llm: LLM, n: int = 3) -> list[str]:
    """Ask the LLM for n alternative phrasings in regulatory terminology.

    The Code does not use everyday words like "allergen", so a question
    phrased the way a user speaks can score worse than one phrased the way
    the regulation is written. Always returns the original question first,
    so a failed or empty rewrite degrades to a single-query search rather
    than breaking.
    """
    prompt = (
        f"Rewrite the following question as {n} alternative phrasings, using "
        "the terminology of food regulation rather than everyday language.\n"
        "Reply with exactly one phrasing per line. No numbering, no bullet "
        "points, no commentary, nothing else.\n\n"
        f"Question: {question}"
    )
    try:
        completion = llm.complete(prompt)
        lines = [l.strip() for l in completion.text.splitlines() if l.strip()]
    except Exception:
        lines = []
    return [question] + lines[:n]


def rrf_merge(ranked_lists: list[list[Hit]], k: int = 5, rrf_k: int = 60) -> list[Hit]:
    """Merge ranked hit lists by reciprocal rank fusion.

    Each chunk's fused score is sum(1 / (rrf_k + rank)) across the lists it
    appears in, rank starting at 1. RRF is used instead of averaging cosine
    scores because scores from different query vectors are not directly
    comparable; a chunk that ranks well across several phrasings is the
    signal we want, and RRF only needs each list's rank order to find it.
    """
    scores: dict[int, float] = {}
    chunks: dict[int, Chunk] = {}
    for ranked in ranked_lists:
        for rank, hit in enumerate(ranked, start=1):
            key = id(hit.chunk)
            scores[key] = scores.get(key, 0.0) + 1.0 / (rrf_k + rank)
            chunks.setdefault(key, hit.chunk)

    fused = [Hit(chunk=chunks[key], score=score) for key, score in scores.items()]
    fused.sort(key=lambda h: h.score, reverse=True)
    return fused[:k]


def _resolve_references(store: VectorStore, hits: list[Hit]) -> dict[int, Chunk]:
    """Extract and resolve cross references from hits, one hop.

    Returns candidate chunks keyed by id(), excluding anything already in
    hits or sharing a section with the hit that referenced it.
    """
    original_ids = {id(h.chunk) for h in hits}

    references: list[tuple[str, str, Chunk]] = []
    seen_refs: set[tuple[str, str]] = set()
    for hit in hits:
        if len(references) >= MAX_REFERENCES:
            break
        for kind, value in extract_references(hit.chunk.text):
            if (kind, value) in seen_refs:
                continue
            seen_refs.add((kind, value))
            references.append((kind, value, hit.chunk))
            if len(references) >= MAX_REFERENCES:
                break

    candidates: dict[int, Chunk] = {}
    for kind, value, source in references:
        resolved = (
            store.by_schedule(value) if kind == "schedule" else store.by_section(value)
        )
        for c in resolved:
            if id(c) in original_ids:
                continue
            if c.section and source.section and c.section == source.section:
                continue
            candidates.setdefault(id(c), c)
    return candidates


class Retriever:
    def __init__(self, store: VectorStore, embedder: Embedder) -> None:
        self.store = store
        self.embedder = embedder

    def search(self, question: str, jurisdiction: str = "FSANZ", k: int = 5) -> list[Hit]:
        vector = self.embedder.embed_query(question)
        return self.store.search(vector, jurisdiction=jurisdiction, k=k)

    def search_with_references(
        self,
        question: str,
        jurisdiction: str = "FSANZ",
        k: int = 5,
        max_extra: int = 4,
    ) -> list[Hit]:
        """Search, then follow cross references found in the hits, one hop.

        References found inside chunks added by expansion are not followed
        further. Candidates are capped at max_extra, chosen by cosine
        similarity to the question, so a schedule with hundreds of chunks
        cannot blow out the context window.
        """
        vector = self.embedder.embed_query(question)
        hits = self.store.search(vector, jurisdiction=jurisdiction, k=k)
        if not hits:
            return hits
        return self._expand(hits, vector, max_extra=max_extra)

    def search_multi(
        self, questions: list[str], jurisdiction: str = "FSANZ", k: int = 5
    ) -> list[Hit]:
        """Search each phrasing separately, merge by reciprocal rank fusion."""
        ranked_lists = [self.search(q, jurisdiction=jurisdiction, k=k) for q in questions]
        return rrf_merge(ranked_lists, k=k)

    def expand_references(
        self, question: str, hits: list[Hit], max_extra: int = 4
    ) -> list[Hit]:
        """Follow cross references in an already-built hit list, one hop.

        For use after search_multi, where the ranking already merged several
        phrasings and a fresh single-vector search isn't wanted. Candidates
        are still scored against the original question, not the phrasings.
        """
        if not hits:
            return hits
        vector = self.embedder.embed_query(question)
        return self._expand(hits, vector, max_extra=max_extra)

    def _expand(self, hits: list[Hit], vector: np.ndarray, max_extra: int = 4) -> list[Hit]:
        candidates = _resolve_references(self.store, hits)
        if not candidates:
            return hits

        extra_chunks = list(candidates.values())
        extra_vectors = self.embedder.embed_documents([c.text for c in extra_chunks])
        scores = extra_vectors @ vector

        order = np.argsort(-scores)[:max_extra]
        extra = [Hit(chunk=extra_chunks[i], score=float(scores[i])) for i in order]

        return hits + extra


def main(question: str, index_dir: str = "index", k: int = 5) -> None:
    store = LocalVectorStore.load(index_dir)
    retriever = Retriever(store, Embedder())

    print(f"\nQ: {question}\n")
    for rank, hit in enumerate(retriever.search(question, k=k), start=1):
        c = hit.chunk
        title = f' "{c.section_title}"' if c.section_title else ""
        print(f"{rank}. [{hit.score:.3f}] {c.citation()}{title}")
        print(f"   {' '.join(c.text.split())[:220]}...\n")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "What must appear on a packaged food label?")
