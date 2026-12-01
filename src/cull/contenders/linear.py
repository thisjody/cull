"""Contender 2: logistic regression on TF-IDF, trained only on the topic's seed documents.

Fixed settings (chosen before any scoring, not tuned):
- TfidfVectorizer(lowercase, English stop words, sublinear_tf, min_df=1), fitted
  on the training documents only; each document truncated to MAX_CHARS characters;
- LogisticRegression(C=1.0, class_weight="balanced", solver="liblinear", max_iter=1000);
- score = predicted probability of relevance.

Training touches only seed ids: `fit` refuses any id outside the allowed seed set,
and fetches text only for the ids it is given (the leakage test spies on that).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np

MAX_CHARS = 100_000
PARAMS = {
    "vectorizer": "tfidf",
    "stop_words": "english",
    "sublinear_tf": True,
    "min_df": 1,
    "C": 1.0,
    "class_weight": "balanced",
    "solver": "liblinear",
    "max_iter": 1000,
    "max_chars": MAX_CHARS,
}

GetText = Callable[[Sequence[str]], list[str]]


class LeakageError(RuntimeError):
    """A non-seed document reached model training."""


def fit(train_ids: Sequence[str], train_labels: Sequence[int], get_text: GetText, allowed: frozenset[str]):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline

    outside = set(train_ids) - set(allowed)
    if outside:
        raise LeakageError(f"{len(outside)} training ids are not seed documents")
    if len(train_ids) != len(train_labels):
        raise ValueError("one label per training id")
    if len(set(train_labels)) < 2:
        raise ValueError("training needs both classes")
    texts = [t[:MAX_CHARS] for t in get_text(list(train_ids))]
    model = make_pipeline(
        TfidfVectorizer(lowercase=True, stop_words=PARAMS["stop_words"], sublinear_tf=PARAMS["sublinear_tf"], min_df=PARAMS["min_df"], dtype=np.float32),
        LogisticRegression(C=PARAMS["C"], class_weight=PARAMS["class_weight"], solver=PARAMS["solver"], max_iter=PARAMS["max_iter"]),
    )
    model.fit(texts, np.asarray(train_labels))
    return model


def score(model, ids: Sequence[str], get_text: GetText) -> np.ndarray:
    texts = [t[:MAX_CHARS] for t in get_text(list(ids))]
    return np.asarray(model.predict_proba(texts)[:, 1], dtype=np.float64)
