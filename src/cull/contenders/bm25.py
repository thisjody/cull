"""Contender 1: BM25 keyword search (bm25s), the request text as the query.

One index over the whole collection, so the collection statistics (IDF, average
length) are those of the 685,592 documents. A topic's scored-set scores are a
lookup into the full-collection scores, so the sample estimate and the full run
sent to NIST's toolkit rank the same documents with the same scores.

Fixed settings (chosen before any scoring): bm25s method "lucene", k1=1.5,
b=0.75 (its defaults), English stopwords, English Snowball stemmer (PyStemmer),
each document truncated to its first MAX_CHARS characters (affects the ~0.7% of
documents longer than that).

Memory: the corpus is ~4 GB of text. Documents are tokenised in chunks with one
shared vocabulary and each document's token ids kept as an int32 array, which
bm25s's index builder accepts (it iterates documents one at a time).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

import numpy as np

MAX_CHARS = 100_000
CHUNK = 20_000
PARAMS = {"method": "lucene", "k1": 1.5, "b": 0.75, "stopwords": "en", "stemmer": "english", "max_chars": MAX_CHARS}


def _tokenizer():
    import Stemmer
    from bm25s.tokenization import Tokenizer

    return Tokenizer(stemmer=Stemmer.Stemmer(PARAMS["stemmer"]), stopwords=PARAMS["stopwords"])


class Index:
    def __init__(self, tokenizer, retriever):
        self.tokenizer = tokenizer
        self.retriever = retriever


def build_index(texts: Sequence[str] | Iterable[str], n: int | None = None) -> Index:
    import bm25s

    tok = _tokenizer()
    ids: list[np.ndarray] = []
    buf: list[str] = []

    def flush() -> None:
        out = tok.tokenize(buf, update_vocab=True, return_as="ids", show_progress=False)
        ids.extend(np.asarray(d, dtype=np.int32) for d in out)
        buf.clear()

    for t in texts:
        buf.append(t[: PARAMS["max_chars"]])
        if len(buf) >= CHUNK:
            flush()
    if buf:
        flush()
    vocab = tok.get_vocab_dict()
    retriever = bm25s.BM25(method=PARAMS["method"], k1=PARAMS["k1"], b=PARAMS["b"])
    retriever.index((ids, vocab), show_progress=False)
    return Index(tok, retriever)


def score_all(index: Index, query: str) -> np.ndarray:
    """BM25 score of every indexed document for `query` (index order)."""
    q = index.tokenizer.tokenize([query], update_vocab=False, return_as="string", show_progress=False)[0]
    q = [w for w in q if w in index.retriever.vocab_dict]
    return np.asarray(index.retriever.get_scores(q), dtype=np.float64)
