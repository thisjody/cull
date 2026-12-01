"""No-leakage property tests (hypothesis), on synthetic judgments and seed sets.

1. No document in a topic's seed set appears in that topic's scored set.
2. Model training only ever receives (and only ever reads text for) seed ids.
"""

from __future__ import annotations

import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from cull import data as D
from cull import estimator as E
from cull.contenders import linear
from cull.pipeline import linear_topic

TOPIC = 206


@st.composite
def world(draw):
    n = draw(st.integers(min_value=12, max_value=80))
    docids = [f"3.{i}.X" + ("" if i % 3 else ".1") for i in range(n)]
    strata = draw(st.lists(st.sampled_from(D.STRATA), min_size=n, max_size=n))
    labels = draw(st.lists(st.sampled_from(D.QREL_LABELS), min_size=n, max_size=n))
    qrels = pd.DataFrame({"topic": TOPIC, "docid": docids, "stratum": strata, "label": labels})
    # Seed: a random subset of the collection (overlapping judged docs), labels in all four codes,
    # with at least one 0 and one 1 so training is possible; repeats allowed.
    picks = draw(st.lists(st.integers(0, n - 1), min_size=2, max_size=n))
    slabels = draw(st.lists(st.sampled_from(D.SEED_LABELS), min_size=len(picks), max_size=len(picks)))
    slabels[0], slabels[1] = 0, 1
    if picks[0] == picks[1]:
        picks[1] = (picks[1] + 1) % n
    seed = pd.DataFrame(
        {
            "docid_2009": [docids[i] for i in picks],
            "topic": TOPIC,
            "label": slabels,
            "docid": [docids[i] for i in picks],
        }
    )
    # A second topic's seed set must not affect this topic.
    other = pd.DataFrame({"docid_2009": docids[:2], "topic": 201, "label": [0, 1], "docid": docids[:2]})
    return qrels, pd.concat([seed, other], ignore_index=True)


@settings(max_examples=150, deadline=None)
@given(world())
def test_seed_docs_never_in_scored_set(w):
    qrels, seed = w
    excl = D.seed_ids(seed, TOPIC)
    s = E.build_sample(qrels, excl)
    assert not set(s.docids) & excl
    # every judged non-seed document is scored
    judged = set(qrels.loc[qrels["label"] >= 0, "docid"])
    assert set(s.docids) == judged - excl


@settings(max_examples=100, deadline=None)
@given(world())
def test_training_only_sees_seed_ids(w):
    qrels, seed = w
    excl = D.seed_ids(seed, TOPIC)
    sample = E.build_sample(qrels, excl)
    ts = D.training_set(seed, TOPIC)
    if len(set(ts.labels)) < 2:
        return  # conflicts removed one class; nothing to train
    requested: list[list[str]] = []

    def make_getter(ids):
        held = frozenset(ids)

        def get_text(req):
            requested.append(list(req))
            return [f"text {r}" for r in req]

        get_text.known = held
        return get_text

    calls_before_scoring: list[list[str]] = []
    orig_score = linear.score

    def spy_score(model, ids, get_text):
        calls_before_scoring.extend(requested)
        return orig_score(model, ids, get_text)

    linear.score, saved = spy_score, linear.score
    try:
        if len(sample) == 0:
            return
        linear_topic(seed, TOPIC, sample, make_getter)
    finally:
        linear.score = saved
    trained_on = {d for call in calls_before_scoring for d in call}
    assert trained_on <= excl
    assert trained_on <= {d for d, lab in zip(ts.docids, ts.labels, strict=True) if lab in (0, 1)}


def test_fit_refuses_non_seed_ids():
    with pytest.raises(linear.LeakageError):
        linear.fit(["a", "b"], [0, 1], lambda ids: ["x"] * len(ids), allowed=frozenset({"a"}))


def test_training_set_drops_minus_labels_and_conflicts():
    seed = pd.DataFrame(
        {
            "docid_2009": ["a", "b", "b2", "c", "d", "e"],
            "topic": TOPIC,
            "label": [1, 0, 1, -1, -2, 0],
            "docid": ["a", "b", "b", "c", "d", "e"],
        }
    )
    ts = D.training_set(seed, TOPIC)
    assert ts.docids == ("a", "e")
    assert ts.labels == (1, 0)
    assert ts.n_conflicting_docs == 1
    assert D.seed_ids(seed, TOPIC) == frozenset("abcde")
