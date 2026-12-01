"""Contender 1: BM25 keyword search (bm25s), the request text as the query.

One index over the whole collection, so the collection statistics (IDF, average
length) are those of the 685,592 documents. A topic's scored-set scores are a
lookup into the full-collection scores, so the sample estimate and the full run
sent to NIST's toolkit rank the same documents with the same scores.

Fixed settings (chosen before any scoring): bm25s defaults (method "lucene",
k1=1.5, b=0.75), English stopwords, English Snowball stemmer (PyStemmer), each
document truncated to its first MAX_CHARS characters.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

MAX_CHARS = 100_000
PARAMS = {"method": "lucene", "k1": 1.5, "b": 0.75, "stopwords": "en", "stemmer": "english", "max_chars": MAX_CHARS}


def _stemmer():
    import Stemmer

    return Stemmer.Stemmer(PARAMS["stemmer"])


def build_index(texts: Sequence[str]):
    import bm25s

    stemmer = _stemmer()
    corpus = [t[: PARAMS["max_chars"]] for t in texts]
    tokens = bm25s.tokenize(corpus, stopwords=PARAMS["stopwords"], stemmer=stemmer, show_progress=False)
    del corpus
    retriever = bm25s.BM25(method=PARAMS["method"], k1=PARAMS["k1"], b=PARAMS["b"])
    retriever.index(tokens, show_progress=False)
    return retriever


def score_all(retriever, query: str) -> np.ndarray:
    """BM25 score of every indexed document for `query` (index order)."""
    import bm25s

    q = bm25s.tokenize([query], stopwords=PARAMS["stopwords"], stemmer=_stemmer(), show_progress=False, return_ids=False)
    # get_scores takes the query as a list of token strings.
    return np.asarray(retriever.get_scores(q[0]), dtype=np.float64)
