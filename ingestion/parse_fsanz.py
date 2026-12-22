"""
Parse the FSANZ Food Standards Code into chunks with clause level metadata.

Unlike the phase one parser, this does not chunk per page. It reconstructs
sections first, so a clause that spans a page break stays intact, and every
chunk knows which Standard and section it came from.
"""
import hashlib
import re
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

# The Code writes section numbers as 1.1.1-1, using an em dash. Different
# pdftotext builds render that dash differently: some emit the real character,
# others emit two ASCII hyphens. Accept every form, or section metadata is
# silently lost on some machines and not others.
DASH = r'(?:\u2014|\u2013|--|-)'
SECTION_RE = re.compile(r'^\s*(\d+\.\d+\.\d+)' + DASH + r'(\d+)\s{2,}(\S.*?)\s*$')
FOOTER_RE = re.compile(r'\b(Standard\s+\d+\.\d+\.\d+|Schedule\s+\d+)\b')
NOISE_RE = re.compile(
    r'^\s*(?:'
    r'Authorised Version.*|'
    r'Federal Register of Legislation.*|'
    r'Compilation No\..*|'
    r'(?:As at\s+)?\d{1,2}\s+\w+\s+\d{4}\s+(?:Standard\s+\d+\.\d+\.\d+|Schedule\s+\d+)\s*|'
    r'(?:As at\s+)?\d{1,2}\s+\w+\s+\d{4}\s*|'
    r'Standard\s+\d+\.\d+\.\d+\s*|'
    r'Schedule\s+\d+\s*|'
    r'_{3,}\s*|'
    r'\s*'
    r')$'
)

# Pages before the body begins are cover, terms of use and contents.
FRONT_MATTER_PAGES = 16

CHUNK_CHARS = 1200
OVERLAP_CHARS = 150

DOCUMENT_ID = "fsanz-food-standards-code"
DOCUMENT_VERSION = "March 2025 compilation"


def get_pdftotext_version() -> str:
    """pdftotext writes its version banner to stderr and exits non-zero for -v.

    Different Poppler builds space SECTION_RE's two-space gap differently, so
    the extractor version is provenance for every chunk count this produces,
    not just a nicety. "unknown" rather than failing: this is provenance, not
    a gate.
    """
    try:
        proc = subprocess.run(["pdftotext", "-v"], capture_output=True, text=True)
    except (FileNotFoundError, OSError):
        return "unknown"
    lines = proc.stderr.strip().splitlines()
    return lines[0] if lines else "unknown"


def sha256_of_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def extract_pages(pdf_path: str) -> list[str]:
    try:
        proc = subprocess.run(
            ["pdftotext", "-layout", str(pdf_path), "-"],
            capture_output=True, check=True,
        )
    except FileNotFoundError:
        raise SystemExit(
            "pdftotext not found. Install Poppler and add its bin folder to PATH.\n"
            "Windows builds: https://github.com/oschwartz10612/poppler-windows/releases"
        )
    # Decode explicitly. text=True uses the machine's default encoding,
    # which is cp1252 on Windows and fails on this document.
    return proc.stdout.decode("utf-8", errors="replace").split("\f")


def clean(page: str) -> str:
    return "\n".join(l for l in page.split("\n") if not NOISE_RE.match(l))


def build_units(pages: list[str]) -> list[dict]:
    """Walk the document and group text into sections carrying their metadata."""
    units: list[dict] = []
    current_container = None          # "Standard 1.3.1" or "Schedule 15"
    current_section = None            # e.g. ("1.3.1", "5", "Limitation on use...")
    buffer: list[str] = []
    start_page = 1

    def flush(end_page: int) -> None:
        text = "\n".join(buffer).strip()
        if not text or not current_container:
            return
        kind, number = current_container.split(maxsplit=1)
        units.append({
            "container_type": kind,
            "container": current_container,
            "standard": number if kind == "Standard" else None,
            "schedule": number if kind == "Schedule" else None,
            "section": f"{current_section[0]}-{current_section[1]}" if current_section else None,
            "section_title": current_section[2] if current_section else None,
            "page_start": start_page,
            "page_end": end_page,
            "text": text,
        })

    for i, raw in enumerate(pages, start=1):
        tail = "\n".join(raw.strip().split("\n")[-6:])
        found = FOOTER_RE.findall(tail)

        for line in clean(raw).split("\n"):
            m = SECTION_RE.match(line)
            if m:
                flush(i)
                buffer = []
                start_page = i
                current_section = (m.group(1), m.group(2), m.group(3))
                current_container = f"Standard {m.group(1)}"
                buffer.append(f"{m.group(1)}-{m.group(2)} {m.group(3)}")
            else:
                buffer.append(line)

        # A contents page lists many labels; a body page footer repeats one.
        crowded = len(set(FOOTER_RE.findall(raw))) > 2
        if (found and not SECTION_RE.search(raw)
                and i > FRONT_MATTER_PAGES and not crowded):
            label = found[-1]
            if label != current_container:
                flush(i)
                buffer = []
                start_page = i
                current_container = label
                current_section = None

    flush(len(pages))
    return units


def split_text(text: str) -> list[str]:
    """Split on paragraph boundaries, packing up to CHUNK_CHARS."""
    if len(text) <= CHUNK_CHARS:
        return [text]
    paras = [p for p in re.split(r'\n\s*\n', text) if p.strip()]
    chunks, cur = [], ""
    for p in paras:
        if len(cur) + len(p) + 2 <= CHUNK_CHARS:
            cur = f"{cur}\n\n{p}" if cur else p
        else:
            if cur:
                chunks.append(cur)
            cur = (cur[-OVERLAP_CHARS:] + "\n\n" + p) if cur else p
            while len(cur) > CHUNK_CHARS:
                chunks.append(cur[:CHUNK_CHARS])
                cur = cur[CHUNK_CHARS - OVERLAP_CHARS:]
    if cur.strip():
        chunks.append(cur)
    return chunks


def main(pdf_path: str, out_path: str, jurisdiction: str = "FSANZ") -> None:
    extractor = get_pdftotext_version()
    print(f"pdftotext: {extractor}")

    pages = extract_pages(pdf_path)
    print(f"pages: {len(pages)}")

    units = build_units(pages)
    print(f"sections/containers reconstructed: {len(units)}")

    chunks = []
    for u in units:
        for part in split_text(u["text"]):
            if len(part.strip()) < 60:
                continue
            chunks.append({
                "jurisdiction": jurisdiction,
                "document_id": DOCUMENT_ID,
                "document_version": DOCUMENT_VERSION,
                "container": u["container"],
                "standard": u["standard"],
                "schedule": u["schedule"],
                "section": u["section"],
                "section_title": u["section_title"],
                "page_start": u["page_start"],
                "page_end": u["page_end"],
                "text": part.strip(),
            })

    out_file = Path(out_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(chunks, ensure_ascii=False, indent=2), encoding="utf-8")

    with_section = sum(1 for c in chunks if c["section"])
    with_container = sum(1 for c in chunks if c["container"])
    lengths = [len(c["text"]) for c in chunks]
    pct_container = with_container / len(chunks) * 100
    pct_section = with_section / len(chunks) * 100
    print(f"chunks: {len(chunks)}")
    print(f"  with Standard or Schedule: {with_container} ({pct_container:.1f}%)")
    print(f"  with section number:       {with_section} ({pct_section:.1f}%)")
    print(f"  avg chars {sum(lengths)//len(lengths)}, max {max(lengths)}")
    print(f"written: {out_file}")

    manifest = {
        "source_pdf": pdf_path,
        "source_sha256": sha256_of_file(pdf_path),
        "extractor": extractor,
        "parsed_at": datetime.now(timezone.utc).isoformat(),
        "document_id": DOCUMENT_ID,
        "document_version": DOCUMENT_VERSION,
        "chunk_count": len(chunks),
        "section_count": with_section,
        "pct_with_standard_or_schedule": round(pct_container, 1),
        "pct_with_section_number": round(pct_section, 1),
    }
    manifest_path = out_file.with_name(out_file.stem + ".manifest.json")
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"manifest written: {manifest_path}")


if __name__ == "__main__":
    import sys
    main(sys.argv[1], sys.argv[2])
