"""
Vector store interface and a local, file backed implementation.

The pipeline talks to VectorStore only. Swapping the local store for pgvector
later means writing one new class, not changing the pipeline, the prompts or
the API.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Protocol

import numpy as np


@dataclass
class Chunk:
    """A retrievable piece of a regulatory document."""
    jurisdiction: str
    document_id: str
    document_version: str
    container: str            # "Standard 1.1.2" or "Schedule 15"
    standard: str | None
    schedule: str | None
    section: str | None       # "1.1.2-2"
    section_title: str | None
    page_start: int
    page_end: int
    text: str

    def citation(self) -> str:
        """Human readable citation, built from metadata rather than generated."""
        parts = [self.container]
        if self.section:
            parts.append(f"section {self.section}")
        if self.page_start == self.page_end:
            parts.append(f"page {self.page_start}")
        else:
            parts.append(f"pages {self.page_start}-{self.page_end}")
        return ", ".join(parts)


@dataclass
class Hit:
    chunk: Chunk
    score: float


class VectorStore(Protocol):
    def add(self, chunks: list[Chunk], vectors: np.ndarray) -> None: ...
    def search(self, vector: np.ndarray, jurisdiction: str, k: int) -> list[Hit]: ...
    def delete_document(self, document_id: str) -> None: ...
    def count(self) -> int: ...
    def by_section(self, section: str) -> list[Chunk]: ...
    def by_schedule(self, schedule: str) -> list[Chunk]: ...


class LocalVectorStore:
    """
    Numpy backed store, persisted as two files.

    Exact cosine similarity over every vector. At a few thousand chunks this is
    sub millisecond, so no approximate index is needed. Replace with pgvector
    when the corpus or the deployment requires it.
    """

    def __init__(self) -> None:
        self.chunks: list[Chunk] = []
        self.vectors: np.ndarray | None = None
        self._by_section: dict[str, list[Chunk]] = {}
        self._by_section_prefix: dict[str, list[Chunk]] = {}
        self._by_schedule: dict[str, list[Chunk]] = {}

    def _build_lookup_maps(self) -> None:
        self._by_section = {}
        self._by_section_prefix = {}
        self._by_schedule = {}
        for c in self.chunks:
            if c.section:
                self._by_section.setdefault(c.section, []).append(c)
                prefix = c.section.split("-", 1)[0]
                self._by_section_prefix.setdefault(prefix, []).append(c)
            if c.schedule:
                self._by_schedule.setdefault(c.schedule, []).append(c)

    def by_section(self, section: str) -> list[Chunk]:
        """Exact clause match for "1.2.4-5", prefix match for a bare
        standard number like "1.2.1" (matches every clause under it)."""
        if "-" in section:
            return list(self._by_section.get(section, []))
        return list(self._by_section_prefix.get(section, []))

    def by_schedule(self, schedule: str) -> list[Chunk]:
        return list(self._by_schedule.get(schedule, []))

    def add(self, chunks: list[Chunk], vectors: np.ndarray) -> None:
        if len(chunks) != vectors.shape[0]:
            raise ValueError("chunk count and vector count must match")
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        vectors = vectors / np.clip(norms, 1e-12, None)
        self.chunks.extend(chunks)
        self.vectors = vectors if self.vectors is None else np.vstack([self.vectors, vectors])
        self._build_lookup_maps()

    def search(self, vector: np.ndarray, jurisdiction: str, k: int = 5) -> list[Hit]:
        if self.vectors is None or not self.chunks:
            return []
        q = vector / max(float(np.linalg.norm(vector)), 1e-12)
        scores = self.vectors @ q

        mask = np.array([c.jurisdiction == jurisdiction for c in self.chunks])
        scores = np.where(mask, scores, -np.inf)

        k = min(k, int(mask.sum()))
        if k <= 0:
            return []
        top = np.argpartition(-scores, k - 1)[:k]
        top = top[np.argsort(-scores[top])]
        return [Hit(chunk=self.chunks[i], score=float(scores[i])) for i in top]

    def delete_document(self, document_id: str) -> None:
        keep = [i for i, c in enumerate(self.chunks) if c.document_id != document_id]
        self.chunks = [self.chunks[i] for i in keep]
        self.vectors = self.vectors[keep] if self.vectors is not None else None
        self._build_lookup_maps()

    def count(self) -> int:
        return len(self.chunks)

    # ---------- persistence ----------

    def save(self, directory: str | Path) -> None:
        d = Path(directory)
        d.mkdir(parents=True, exist_ok=True)
        (d / "chunks.json").write_text(
            json.dumps([asdict(c) for c in self.chunks], ensure_ascii=False),
            encoding="utf-8",
        )
        np.save(d / "vectors.npy", self.vectors)

    @classmethod
    def load(cls, directory: str | Path) -> "LocalVectorStore":
        d = Path(directory)
        store = cls()
        store.chunks = [Chunk(**c) for c in json.loads((d / "chunks.json").read_text(encoding="utf-8"))]
        store.vectors = np.load(d / "vectors.npy")
        store._build_lookup_maps()
        return store
