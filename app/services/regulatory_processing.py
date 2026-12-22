import re
from dataclasses import dataclass


class RegulatoryProcessingError(Exception):
    """Raised when regulatory text cannot be processed."""


@dataclass
class RegulatoryChunk:
    """Represents a searchable chunk of a regulatory document."""

    chunk_id: str
    text: str
    country_code: str
    document_name: str
    document_type: str
    source_key: str
    chunk_index: int
    jurisdiction: str | None = None
    container: str | None = None
    section: str | None = None
    section_title: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    document_version: str | None = None

    def __post_init__(self) -> None:
        self.country_code = self.country_code.strip().upper()
        if self.jurisdiction is not None:
            self.jurisdiction = (
                self.jurisdiction.strip().upper() or None
            )

    def to_metadata(self) -> dict:
        metadata = {
            "country_code": self.country_code,
            "document_name": self.document_name,
            "document_type": self.document_type,
            "source_key": self.source_key,
            "chunk_index": self.chunk_index,
            "text": self.text,
            "jurisdiction": self.jurisdiction,
            "container": self.container,
            "section": self.section,
            "section_title": self.section_title,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "document_version": self.document_version,
        }
        return {
            key: value
            for key, value in metadata.items()
            if value is not None
        }


class RegulatoryProcessingService:
    """Cleans and splits regulatory text into searchable chunks."""

    def __init__(
        self,
        chunk_size: int = 1200,
        chunk_overlap: int = 200,
    ):
        if chunk_size <= 0:
            raise ValueError("chunk_size must be greater than zero.")

        if chunk_overlap < 0:
            raise ValueError("chunk_overlap cannot be negative.")

        if chunk_overlap >= chunk_size:
            raise ValueError(
                "chunk_overlap must be smaller than chunk_size."
            )

        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    @staticmethod
    def clean_text(text: str) -> str:
        if not text or not text.strip():
            raise RegulatoryProcessingError(
                "Regulatory document contains no usable text."
            )

        text = text.replace("\x00", " ")
        text = re.sub(r"\r\n?", "\n", text)
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text)

        return text.strip()

    def split_text(self, text: str) -> list[str]:
        cleaned = self.clean_text(text)

        if len(cleaned) <= self.chunk_size:
            return [cleaned]

        chunks = []
        start = 0

        while start < len(cleaned):
            end = min(start + self.chunk_size, len(cleaned))

            if end < len(cleaned):
                paragraph_break = cleaned.rfind(
                    "\n",
                    start,
                    end,
                )

                sentence_break = cleaned.rfind(
                    ". ",
                    start,
                    end,
                )

                preferred_break = max(
                    paragraph_break,
                    sentence_break,
                )

                if preferred_break > start:
                    end = preferred_break + 1

            chunk = cleaned[start:end].strip()

            if chunk:
                chunks.append(chunk)

            if end >= len(cleaned):
                break

            next_start = end - self.chunk_overlap

            if next_start <= start:
                next_start = end

            start = next_start

        return chunks

    def create_chunks(
        self,
        text: str,
        country_code: str,
        document_name: str,
        document_type: str,
        source_key: str,
        jurisdiction: str | None = None,
        container: str | None = None,
        section: str | None = None,
        section_title: str | None = None,
        page_start: int | None = None,
        page_end: int | None = None,
        document_version: str | None = None,
    ) -> list[RegulatoryChunk]:

        text_chunks = self.split_text(text)

        safe_source = re.sub(
            r"[^a-zA-Z0-9_-]",
            "-",
            source_key,
        )

        return [
            RegulatoryChunk(
                chunk_id=f"{safe_source}-{index}",
                text=chunk,
                country_code=country_code.upper(),
                document_name=document_name,
                document_type=document_type,
                source_key=source_key,
                chunk_index=index,
                jurisdiction=(
                    jurisdiction.upper()
                    if jurisdiction
                    else None
                ),
                container=container,
                section=section,
                section_title=section_title,
                page_start=page_start,
                page_end=page_end,
                document_version=document_version,
            )
            for index, chunk in enumerate(text_chunks)
        ]
