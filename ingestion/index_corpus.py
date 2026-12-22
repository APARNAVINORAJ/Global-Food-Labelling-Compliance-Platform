"""
Offline indexing job: parse the FSANZ Food Standards Code PDF and index it
into Pinecone through SemanticRetrievalService.

Deliberately outside backend/app: backend/Dockerfile only copies backend/app
into the image, and this script only ever runs by hand or from a one-off
task when the corpus changes, never as part of the running service.

    python ingestion/index_corpus.py [pdf] [--batch-size N] [--start-at N] [--dry-run] [--namespace NS]

--namespace overrides the Pinecone namespace to index into (default: from
config). The resolved index name and namespace are always printed before
indexing starts, read back off the constructed service so what is printed
is what is actually used - the corpus gets indexed into fsanz-nonprod-v1 and
later fsanz-prod-v1, and which one received 3,163 vectors must never depend
on an environment variable invisible in the command and in shell history.
The same line prints on --dry-run too, resolved from config without needing
Pinecone credentials or the pinecone package; if even that cannot be
resolved, it says so rather than guessing.

There are 3,163 chunks in the current corpus, and each needs a Bedrock
embedding call, so a full run takes a while and can be interrupted; rerun
with --start-at the offset printed after the last completed batch to resume
where it left off (chunk ids are deterministic, so re-indexing a batch
overwrites the same Pinecone vectors rather than duplicating them).

--dry-run only ever parses: it must run in an environment that has nothing
but the parser's own dependencies (Poppler's pdftotext on PATH, no pinecone,
no boto3), so app.services.regulatory_processing and app.services.
semantic_retrieval are imported inside index_into_pinecone(), the one
function that actually needs them, rather than at module scope.

Parsing and indexing can also happen on two different machines, e.g. one
with pdftotext but no AWS/Pinecone access, and one the other way round:

    python ingestion/index_corpus.py food_standards_code.pdf --emit-chunks chunks.json
    python ingestion/index_corpus.py --chunks-file chunks.json

--emit-chunks parses as normal (still subject to the extractor guard, since
it still calls pdftotext) and writes the chunks to PATH instead of indexing,
with no Pinecone or Bedrock import on that path either. --chunks-file skips
parsing entirely and indexes straight from that file; it cannot call
pdftotext at all, so the extractor guard does not apply there, but it prints
the extractor version and chunk count recorded in the file's header so
whoever runs it can see what they are about to index. A PDF path and
--chunks-file are mutually exclusive.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"

# backend/app is normally only ever imported with backend/ itself on
# sys.path: its modules import each other as `app.core.config`, `app.
# services...`, not `backend.app...`. Putting backend/ (rather than the repo
# root) on sys.path here means this script's `from app.services... import
# ...` (inside index_into_pinecone, below) loads the exact same module
# identities the backend package uses internally, instead of loading a
# second copy of them under a "backend.app.*" name.
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from parse_fsanz import (  # noqa: E402
    DOCUMENT_VERSION,
    build_units,
    extract_pages,
    get_pdftotext_version,
    sha256_of_file,
    split_text,
)

JURISDICTION = "FSANZ"
COUNTRY_CODE = "AU"
DOCUMENT_TYPE = "standards"

DEFAULT_PDF = REPO_ROOT / "data" / "raw" / "food_standards_code.pdf"
MANIFEST_PATH = Path(__file__).resolve().parent / "index" / "manifest.json"

# The seven fields that carry a chunk's provenance, reported on a sample so a
# --dry-run can confirm they parsed rather than trusting the count alone.
PROVENANCE_FIELDS = (
    "jurisdiction", "container", "section", "section_title",
    "page_start", "page_end", "document_version",
)


def make_chunk_id(source_key: str, index: int) -> str:
    """Deterministic from the document and chunk index, so re-running the
    indexer overwrites the same Pinecone vectors rather than duplicating
    them."""
    digest = hashlib.sha256(source_key.encode("utf-8")).hexdigest()[:16]
    return f"fsanz-{digest}-{index}"


def build_chunks(pdf_path: Path) -> list[dict]:
    """Parsed chunks as plain dicts, one key per RegulatoryChunk constructor
    argument. Kept as dicts rather than RegulatoryChunk instances so parsing
    and reporting never need app.services.regulatory_processing imported;
    index_into_pinecone is what turns them into RegulatoryChunk objects."""
    pages = extract_pages(str(pdf_path))
    units = build_units(pages)

    source_key = str(pdf_path)
    document_name = pdf_path.name

    chunks: list[dict] = []
    index = 0
    for unit in units:
        for part in split_text(unit["text"]):
            if len(part.strip()) < 60:
                continue
            chunks.append({
                "chunk_id": make_chunk_id(source_key, index),
                "text": part.strip(),
                "country_code": COUNTRY_CODE,
                "document_name": document_name,
                "document_type": DOCUMENT_TYPE,
                "source_key": source_key,
                "chunk_index": index,
                "jurisdiction": JURISDICTION,
                "container": unit["container"],
                "section": unit["section"],
                "section_title": unit["section_title"],
                "page_start": unit["page_start"],
                "page_end": unit["page_end"],
                "document_version": DOCUMENT_VERSION,
            })
            index += 1
    return chunks


def report(chunks: list[dict]) -> None:
    print(f"chunks parsed: {len(chunks)}")
    sample = next(
        (c for c in chunks if all(c.get(f) for f in PROVENANCE_FIELDS)),
        None,
    )
    if sample is None:
        print("no chunk had all seven provenance fields populated")
        return
    print("sample chunk provenance:")
    for f in PROVENANCE_FIELDS:
        print(f"  {f}: {sample[f]!r}")


def write_chunks_file(path: Path, chunks: list[dict], extractor: str, pdf_path: Path) -> None:
    """Writes the parsed chunks to PATH as JSON, with a small header so a
    later --chunks-file run can report what it is indexing without
    re-parsing (and without pdftotext installed at all). No Pinecone or
    Bedrock import on this path: sha256_of_file is plain hashlib, imported
    from parse_fsanz alongside its other pure-parsing helpers.
    """
    payload = {
        "extractor": extractor,
        "source_sha256": sha256_of_file(str(pdf_path)),
        "document_version": DOCUMENT_VERSION,
        "chunk_count": len(chunks),
        "chunks": chunks,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    print(f"chunks written to {path}")


def load_chunks_file(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def check_extractor_version(current: str, force: bool) -> None:
    """Compares the installed pdftotext against the one that built the
    existing index (its manifest, not this run). Different Poppler builds
    render section dashes differently and can segment the document into a
    different chunk count and boundaries, so a silent mismatch would produce
    an index inconsistent with whatever was indexed before it.

    No manifest yet (a first run) means nothing to compare against, so this
    passes silently.
    """
    if not MANIFEST_PATH.exists():
        return

    try:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return

    manifest_extractor = manifest.get("extractor")
    if not manifest_extractor or manifest_extractor == current:
        return

    print(f"extractor mismatch: installed {current!r}, index built with {manifest_extractor!r}", file=sys.stderr)
    print(f"existing index chunk count: {manifest.get('chunk_count')!r}", file=sys.stderr)
    if force:
        return
    print(
        "A different pdftotext build can segment the document differently, "
        "producing a different chunk count and section boundaries than the "
        "existing index. Re-run with --force-extractor-mismatch to proceed "
        "anyway.",
        file=sys.stderr,
    )
    raise SystemExit(1)


def resolve_index_target(namespace_override: str | None) -> tuple[str | None, str | None]:
    """Best-effort index name and namespace a run would actually write to,
    without needing Pinecone credentials or the pinecone package itself:
    reads the same config getters SemanticRetrievalService falls back to,
    rather than constructing the service (which requires PINECONE_API_KEY
    and the pinecone package, exactly what --dry-run must not need).

    (None, None) if even that config cannot be read (e.g. running somewhere
    without the backend's own dependencies installed), so the caller can say
    so rather than print a guess.
    """
    try:
        from app.core.config import get_pinecone_index_name, get_pinecone_namespace
    except Exception:
        return None, None
    index_name = get_pinecone_index_name() or None
    namespace = namespace_override or get_pinecone_namespace() or None
    return index_name, namespace


def print_index_target(index_name: str | None, namespace: str | None) -> None:
    if index_name is None or namespace is None:
        print("index/namespace: cannot resolve without Pinecone configuration")
        return
    print(f"index: {index_name}  namespace: {namespace}")


def index_into_pinecone(
    chunks: list[dict], batch_size: int, start_at: int, namespace: str | None = None
) -> None:
    """Converts parsed chunk dicts into RegulatoryChunk and indexes them via
    SemanticRetrievalService. These imports live here, not at module scope,
    so --dry-run never needs pinecone or boto3 installed."""
    from app.services.regulatory_processing import RegulatoryChunk
    from app.services.semantic_retrieval import SemanticRetrievalError, SemanticRetrievalService

    regulatory_chunks = [RegulatoryChunk(**c) for c in chunks]

    service = SemanticRetrievalService(namespace=namespace)

    # Read back off the constructed service, not the argument or config
    # directly, so this reflects SemanticRetrievalService's own fallback to
    # config exactly - what gets printed is what actually gets used. Writing
    # 3,163 vectors to the wrong namespace (nonprod vs prod) because of an
    # invisible environment variable is a quiet, expensive mistake.
    print(f"index: {service.index_name}  namespace: {service.namespace}")

    def on_batch_complete(offset: int) -> None:
        print(f"indexed through chunk {offset} of {len(regulatory_chunks)}")

    try:
        indexed = service.index_chunks(
            regulatory_chunks,
            batch_size=batch_size,
            start_at=start_at,
            on_batch_complete=on_batch_complete,
        )
    except SemanticRetrievalError as e:
        # on_batch_complete already printed the last completed offset;
        # nothing more precise to add beyond how to resume from there.
        print(f"indexing failed: {e}", file=sys.stderr)
        print("resume with: --start-at <last offset printed above>", file=sys.stderr)
        raise SystemExit(1)

    print(f"indexed {indexed} chunks")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Parse the FSANZ Food Standards Code and index it into Pinecone."
    )
    parser.add_argument(
        "pdf", nargs="?", default=None,
        help=f"path to the Food Standards Code PDF (default: {DEFAULT_PDF}); "
             "not used, and not allowed, with --chunks-file",
    )
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--start-at", type=int, default=0)
    parser.add_argument(
        "--dry-run", action="store_true",
        help="parse and report chunk counts without calling Pinecone or Bedrock",
    )
    parser.add_argument(
        "--force-extractor-mismatch", action="store_true",
        help="index anyway even if the installed pdftotext differs from the one that built the existing index",
    )
    parser.add_argument(
        "--emit-chunks", metavar="PATH",
        help="parse and write the built chunks to PATH as JSON, instead of indexing. "
             "No Pinecone or Bedrock import on this path.",
    )
    parser.add_argument(
        "--chunks-file", metavar="PATH",
        help="index from a JSON file previously written by --emit-chunks, skipping "
             "parsing (and pdftotext) entirely.",
    )
    parser.add_argument(
        "--namespace",
        help="Pinecone namespace to index into, e.g. fsanz-nonprod-v1 or fsanz-prod-v1 "
             "(default: from config; unset uses whatever PINECONE_NAMESPACE resolves to).",
    )
    args = parser.parse_args()

    if args.chunks_file and args.pdf:
        parser.error("--chunks-file cannot be combined with a PDF path.")

    if args.chunks_file:
        # Parsing is skipped entirely, so pdftotext / get_pdftotext_version is
        # never called and the extractor guard does not apply here - but
        # whoever runs this still needs to see what they are about to index.
        payload = load_chunks_file(Path(args.chunks_file))
        chunks = payload.get("chunks", [])
        print(f"pdftotext: {payload.get('extractor', 'unknown')} (recorded in {args.chunks_file}, not re-checked)")
        print(f"chunks: {payload.get('chunk_count', len(chunks))}")
    else:
        pdf_path = Path(args.pdf) if args.pdf else DEFAULT_PDF

        extractor = get_pdftotext_version()
        print(f"pdftotext: {extractor}")
        check_extractor_version(extractor, args.force_extractor_mismatch)

        chunks = build_chunks(pdf_path)
        report(chunks)

        if args.emit_chunks:
            write_chunks_file(Path(args.emit_chunks), chunks, extractor, pdf_path)
            return

    if args.dry_run:
        print_index_target(*resolve_index_target(args.namespace))
        return

    index_into_pinecone(
        chunks, batch_size=args.batch_size, start_at=args.start_at, namespace=args.namespace
    )


if __name__ == "__main__":
    main()
