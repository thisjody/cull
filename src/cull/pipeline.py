"""Per-topic contender steps shared by the CLI and the tests."""

from __future__ import annotations

from collections.abc import Callable, Iterable

import numpy as np
import pandas as pd

from cull import data as D
from cull import estimator as E
from cull.contenders import linear

# make_getter(ids) -> get_text callable with a `.known` frozenset of ids it holds.
MakeGetter = Callable[[Iterable[str]], Callable]


def bottom_missing(sample: E.Sample, scores: np.ndarray, known) -> np.ndarray:
    """Documents absent from the corpus cannot be scored: they rank last."""
    mask = np.array([d not in known for d in sample.docids], dtype=bool)
    s = np.asarray(scores, dtype=np.float64).copy()
    s[mask] = -np.inf
    return s


def linear_topic(seed: pd.DataFrame, topic: int, sample: E.Sample, make_getter: MakeGetter) -> tuple[np.ndarray, dict]:
    """Train on the topic's labelled seed documents only, then score the scored set."""
    ts = D.training_set(seed, topic)
    allowed = D.seed_ids(seed, topic)
    train_text = make_getter(ts.docids)
    keep = [i for i, d in enumerate(ts.docids) if d in train_text.known]
    ids = [ts.docids[i] for i in keep]
    labels = [ts.labels[i] for i in keep]
    model = linear.fit(ids, labels, train_text, allowed)
    test_text = make_getter(sample.docids)
    s = linear.score(model, list(sample.docids), test_text)
    info = {
        "train_docs": len(ids),
        "train_relevant": int(sum(labels)),
        "seed_docs_missing_from_corpus": len(ts.docids) - len(ids),
    }
    return bottom_missing(sample, s, test_text.known), info
