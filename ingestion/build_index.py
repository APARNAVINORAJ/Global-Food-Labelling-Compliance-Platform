"""
Build the local vector index from parsed chunks.

    python build_index.py chunks_fsanz.json index/

Reports how many chunks exceed the embedding model's token limit, because
silent truncation is invisible otherwise and costs retrieval accuracy.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from embedder import Embedder
from store import Chunk, LocalVectorStore


def load_manifest(chunks_path: str) -> dict:
    """Read the sidecar manifest parse_fsanz.py writes beside its chunks file.

    If it is missing, note that rather than failing: the index can still be
    built, it just cannot say which PDF or extractor produced its chunks.
    """
    manifest_path = Path(chunks_path).with_name(Path(chunks_path).stem + ".manifest.json")
    if manifest_path.exists():
        return json.loads(manifest_path.read_text(encoding="utf-8"))
    return {"note": f"no manifest found beside {chunks_path}"}


def main(chunks_path: str, index_dir: str) -> None:
    raw = json.loads(Path(chunks_path).read_text(encoding="utf-8"))
    chunks = [Chunk(**c) for c in raw]
    print(f"chunks: {len(chunks)}")

    manifest = load_manifest(chunks_path)

    embedder = Embedder()
    print(f"model: {embedder.model_name}  token limit: {embedder.max_tokens}")

    texts = [c.text for c in chunks]

    counts = [embedder.count_tokens(t) for t in texts]
    over = sum(1 for n in counts if n > embedder.max_tokens)
    print(f"tokens per chunk: avg {sum(counts)//len(counts)}, max {max(counts)}")
    print(f"chunks exceeding the limit (would be truncated): {over} ({over/len(counts)*100:.1f}%)")

    vectors = embedder.embed_documents(texts)
    print(f"vectors: {vectors.shape}")

    store = LocalVectorStore()
    store.add(chunks, vectors)
    store.save(index_dir)

    manifest = {**manifest, "embedding_model": embedder.model_name, "vector_count": int(vectors.shape[0])}
    manifest_path = Path(index_dir) / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    print(f"index written to {index_dir}/  ({store.count()} chunks)")
    print(f"manifest written to {manifest_path}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "index")
