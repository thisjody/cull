"""Contender 1b: dense retrieval, BAAI/bge-small-en-v1.5 via sentence-transformers on CPU.

The request and each scored-set document are embedded; the score is cosine
similarity (embeddings are L2-normalised, so it is the dot product).

Fixed settings (chosen before any scoring):
- model BAAI/bge-small-en-v1.5; the revision actually loaded is recorded;
- documents truncated to MAX_SEQ_LENGTH = 512 tokens (the model's maximum),
  i.e. only each document's first 512 word pieces are read;
- the query carries the model card's retrieval instruction
  "Represent this sentence for searching relevant passages: ".
No full-collection index here; that is phase 2.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

MODEL = "BAAI/bge-small-en-v1.5"
MAX_SEQ_LENGTH = 512
QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "
PARAMS = {"model": MODEL, "max_seq_length": MAX_SEQ_LENGTH, "query_instruction": QUERY_INSTRUCTION, "device": "cpu"}


def load():
    """Load the model from a local snapshot. Returns (model, revision commit sha)."""
    from huggingface_hub import snapshot_download
    from sentence_transformers import SentenceTransformer

    path = snapshot_download(MODEL)
    revision = path.rstrip("/").rsplit("/", 1)[-1]
    m = SentenceTransformer(path, device="cpu")
    m.max_seq_length = MAX_SEQ_LENGTH
    return m, revision


def embed_docs(model, texts: Sequence[str], batch_size: int = 32) -> np.ndarray:
    # Truncate characters generously before tokenising; the tokenizer then cuts at 512 tokens.
    clipped = [t[:8000] for t in texts]
    return model.encode(clipped, batch_size=batch_size, normalize_embeddings=True, show_progress_bar=False)


def embed_query(model, query: str) -> np.ndarray:
    return model.encode([QUERY_INSTRUCTION + query], normalize_embeddings=True, show_progress_bar=False)[0]


def scores(doc_emb: np.ndarray, query_emb: np.ndarray) -> np.ndarray:
    return np.asarray(doc_emb @ query_emb, dtype=np.float64)
