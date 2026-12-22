# AI retrieval pipeline

Ingestion and semantic search over regulatory documents. Runs entirely locally.
No API keys, no paid services, no cloud.

Jira: GFLC-119

## Setup

```bash
pip install -r requirements.txt
```

`pdftotext` is also required, from Poppler.

## Running it

**1. Parse the document into chunks with clause metadata**

```bash
python parse_fsanz.py path/to/food_standards_code.pdf chunks_fsanz.json
```

Reconstructs sections before chunking, so a clause spanning a page break stays
intact. Every chunk carries jurisdiction, document id, document version,
Standard or Schedule, section number, section title and page range.

**2. Build the index**

```bash
python build_index.py chunks_fsanz.json index/
```

Downloads the embedding model on first run, roughly 130MB, then embeds every
chunk. Takes a few minutes. Reports how many chunks exceed the model's token
limit, since silent truncation is otherwise invisible.

**3. Search**

```bash
python retriever.py "Can I add potassium sorbate to a fruit juice?"
```

## Files

| File | Purpose |
|---|---|
| `parse_fsanz.py` | PDF to chunks with clause level metadata |
| `store.py` | `Chunk`, `VectorStore` interface, local numpy implementation |
| `embedder.py` | Embedding model wrapper |
| `build_index.py` | Embeds chunks and writes the index |
| `retriever.py` | Semantic search over the index |

## Design notes

**Citations come from metadata, never from the model.** Each chunk knows which
Standard and section it came from, so a citation is constructed rather than
generated. This is the fix for the phase one problem where the model produced
Standard numbers from its own memory.

**Storage sits behind an interface.** The pipeline only uses `VectorStore`.
Moving to pgvector for deployment means writing one class. Nothing else changes.

**Jurisdiction is a required search argument**, not a filter added later, so
multi jurisdiction support is already wired through even with one country loaded.

**Embedding model.** `BAAI/bge-small-en-v1.5` rather than `all-MiniLM-L6-v2`.
Same 384 dimensions so storage is unchanged, but a 512 token limit instead of
256, so a full legal section fits without truncation. BGE expects an instruction
prefix on the query side only, which `embedder.py` handles.

## Current results

FSANZ Food Standards Code, March 2025 compilation, 852 pages:

- 3,132 chunks
- 100 percent carry a Standard or Schedule
- 83.9 percent of Standard chunks carry an exact section number
- Sections reconstructed across page boundaries

## Not done yet

- Schedule section markers use a different format (`S1-3`) and are not captured
- Overlap occasionally clips mid word
- No language model call, that is the next piece and needs one API key
- No evaluation harness
