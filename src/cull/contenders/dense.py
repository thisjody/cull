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


# ---------------------------------------------------------------- chunked rerun (post-hoc)
#
# PREREGISTRATION.md, change B: a change made after seeing the first H4 result.
# The windows are cull.chunking's, built under the cross-encoder's tokenizer for
# each request (the same windows the PyTorch model reads), taken as character
# spans of the document and embedded without the request (a bi-encoder). A
# document scores its best window's cosine similarity.

CHUNKED_PARAMS = {**PARAMS, "chunked": True, "windows_from": "cross-encoder/ms-marco-MiniLM-L-6-v2 tokenizer", "doc_score": "max window cosine"}


def embed_texts(model, texts: Sequence[str], batch_size: int = 32) -> np.ndarray:
    """Embed already-windowed texts; the tokenizer cuts any window at 512 tokens."""
    return model.encode(list(texts), batch_size=batch_size, normalize_embeddings=True, show_progress_bar=False)


def max_window_scores(window_emb: np.ndarray, owner: np.ndarray, n_docs: int, query_emb: np.ndarray) -> np.ndarray:
    s = np.full(n_docs, -np.inf)
    np.maximum.at(s, owner, np.asarray(window_emb @ query_emb, dtype=np.float64))
    return s
