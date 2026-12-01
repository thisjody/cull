"""Unit tests for the weighted-sample recall estimator (synthetic data only)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from cull import estimator as E
from synth import make_qrels


def tiny_qrels():
    # stratum 100: 2 rows, both judged; stratum 1000000: 10 rows, 2 judged.
    return pd.DataFrame(
        {
            "topic": 206,
            "docid": ["a", "b"] + [f"z{i}" for i in range(10)],
            "stratum": [100, 100] + [1000000] * 10,
            "label": [1, 0] + [1, 0] + [-1] * 8,
        }
    )


def test_weights_are_rows_over_judged():
    w = E.stratum_weights(tiny_qrels())
    assert w == {100: 1.0, 1000000: 5.0}


def test_sample_keeps_judged_minus_excluded():
    s = E.build_sample(tiny_qrels(), exclude={"b"})
    assert set(s.docids) == {"a", "z0", "z1"}
    assert s.n_excluded == 1
    assert s.r_hat == pytest.approx(1.0 + 5.0)


def test_recall_hand_computed():
    s = E.build_sample(tiny_qrels(), exclude=set())
    # docids sorted: a, b, z0, z1 ; weights 1, 1, 5, 5 ; rel 1, 0, 1, 0
    scores = np.array([3.0, 0.0, 2.0, 1.0])  # order: a, z0, z1, b
    # est ranks: a=1, z0=6, z1=11, b=12. R_hat = 6.
    assert E.recall_at_k(s, scores, k=1) == pytest.approx(1 / 6)
    assert E.recall_at_k(s, scores, k=5.9) == pytest.approx(1 / 6)
    assert E.recall_at_k(s, scores, k=6) == pytest.approx(1.0)


def test_ties_broken_by_docid():
    s = E.build_sample(tiny_qrels(), exclude=set())
    # all tied: order a, b, z0, z1 -> est ranks 1, 2, 7, 12
    assert E.recall_at_k(s, np.zeros(4), k=2) == pytest.approx(1 / 6)
    assert E.recall_at_k(s, np.zeros(4), k=7) == pytest.approx(1.0)


def test_nan_scores_rejected():
    s = E.build_sample(tiny_qrels(), exclude=set())
    with pytest.raises(ValueError):
        E.recall_at_k(s, np.array([1.0, np.nan, 0, 0]))


def test_wrong_length_rejected():
    s = E.build_sample(tiny_qrels(), exclude=set())
    with pytest.raises(ValueError):
        E.recall_at_k(s, np.zeros(3))


def test_perfect_fake_synthetic():
    s = E.build_sample(make_qrels(), exclude=set())
    assert s.r_hat < 5000
    e = E.bootstrap_recall(s, E.perfect_scores(s), k=5000, reps=200)
    assert e.recall == pytest.approx(1.0)


def test_random_fake_synthetic_hits_chance_on_average():
    # One random ranking can land far from chance when R_hat rests on a few heavy
    # (rarely sampled) documents; averaged over rankings it must sit near k/N.
    q = make_qrels()
    s = E.build_sample(q, exclude=set())
    k = 0.03 * len(q)
    mean = np.mean([E.recall_at_k(s, E.random_scores(s, seed=i), k=k) for i in range(300)])
    assert mean == pytest.approx(0.03, abs=0.01)


def test_inverted_fake_is_zero():
    s = E.build_sample(make_qrels(), exclude=set())
    e = E.recall_at_k(s, -E.perfect_scores(s), k=1000)
    assert e == pytest.approx(0.0)


def test_bootstrap_is_seeded_and_brackets_point():
    s = E.build_sample(make_qrels(), exclude=set())
    sc = E.random_scores(s, seed=3) + E.perfect_scores(s)
    a = E.bootstrap_recall(s, sc, k=5000, reps=300, seed=7)
    b = E.bootstrap_recall(s, sc, k=5000, reps=300, seed=7)
    assert a == b
    assert a.lo <= a.recall <= a.hi
