"""
Embedding model wrapper.

BAAI/bge-small-en-v1.5 is used rather than all-MiniLM-L6-v2 because it accepts
512 tokens instead of 256, so a full legal section fits without being silently
truncated. Same 384 dimensions, so storage is unchanged. Runs locally on CPU
and costs nothing.

BGE models expect a short instruction prefix on the query side only. Documents
are embedded as they are. Getting this wrong quietly costs accuracy.
"""
from __future__ import annotations

import numpy as np

MODEL_NAME = "BAAI/bge-small-en-v1.5"
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


class Embedder:
    def __init__(self, model_name: str = MODEL_NAME) -> None:
        from sentence_transformers import SentenceTransformer
        self.model_name = model_name
        self.model = SentenceTransformer(model_name)
        self.max_tokens = self.model.max_seq_length

    def embed_documents(self, texts: list[str], batch_size: int = 64) -> np.ndarray:
        return self.model.encode(
            texts,
            batch_size=batch_size,
            show_progress_bar=True,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )

    def embed_query(self, text: str) -> np.ndarray:
        return self.model.encode(
            QUERY_PREFIX + text,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )

    def count_tokens(self, text: str) -> int:
        return len(self.model.tokenizer.encode(text))
