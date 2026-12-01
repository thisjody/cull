"""How many documents exceed a cross-encoder's 512-token window. Counts only.

Tokenizer: cross-encoder/ms-marco-MiniLM-L-6-v2 (a BERT WordPiece tokenizer).
The cross-encoder sees "[CLS] request [SEP] document [SEP]", so a (request,
document) pair is longer than 512 tokens when
    len(request tokens) + len(document tokens) + 3 > 512.
The document alone, "[CLS] document [SEP]", is longer than 512 when
    len(document tokens) + 2 > 512.
The over/under-512 split is exact: each document's first PREFIX_CHARS
characters are tokenised, and only documents whose prefix does not already
settle the question are tokenised in full. A stored count above 512 can
therefore be a lower bound (the prefix's count), not the full length.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"
WINDOW = 512
PREFIX_CHARS = 20_000


def doc_token_counts(corpus: str | Path, tokenizer, batch_size: int = 2000) -> tuple[list[str], np.ndarray]:
    """(docids, number of tokens per document without special tokens), corpus order."""
    ids: list[str] = []
    counts: list[int] = []
    for b in pq.ParquetFile(corpus).iter_batches(batch_size=batch_size, columns=["docid", "text"]):
        d = b.column(0).to_pylist()
        t = b.column(1).to_pylist()
        enc = tokenizer([x[:PREFIX_CHARS] for x in t], add_special_tokens=False)["input_ids"]
        n = [len(e) for e in enc]
        # A prefix can only undercount; recount in full where the prefix is short of the window.
        redo = [i for i, x in enumerate(t) if len(x) > PREFIX_CHARS and n[i] <= WINDOW]
        if redo:
            full = tokenizer([t[i] for i in redo], add_special_tokens=False)["input_ids"]
            for i, e in zip(redo, full, strict=True):
                n[i] = len(e)
        ids.extend(d)
        counts.extend(n)
    return ids, np.asarray(counts, dtype=np.int64)


def share(mask: np.ndarray) -> dict:
    n = int(mask.size)
    k = int(mask.sum())
    return {"docs": n, "over_512": k, "pct": round(100.0 * k / n, 2) if n else None}
