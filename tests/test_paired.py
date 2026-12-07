"""Amendment 1: the paired-difference rule and the bulk what-if row (synthetic data only)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from cull import estimator as E
from synth import make_qrels


def _sample():
    return E.build_sample(make_qrels(seed=1), exclude=set())


# ------------------------------------------------ resample counts == resample sort


@settings(max_examples=60, deadline=None)
@given(st.integers(0, 10_000), st.floats(1.0, 400.0))
def test_counts_recall_equals_expanded_resample(seed, k):
    """Recall from per-document copy counts equals recall from the expanded,
    re-sorted resample (the single-contender bootstrap's method)."""
    rng = np.random.default_rng(seed)
    n = int(rng.integers(3, 40))
    w = rng.choice([1.0, 2.5, 7.3, 13.0], size=n)
    rel = rng.integers(0, 2, size=n)
    c = rng.integers(0, 4, size=n)
    if (c * rel).sum() == 0:
        c[np.flatnonzero(rel)[:1]] = 1
        if (c * rel).sum() == 0:
            return
    idx = np.repeat(np.arange(n), c)  # ranked positions, copies adjacent, order kept
    expected = E._recall_sorted(w[idx], rel[idx], k)
    got = E._recall_counts(w, rel, c[None, :].astype(np.float64), k)[0]
    assert got == pytest.approx(expected, abs=1e-12)


# ------------------------------------------------ paired difference


def test_paired_identical_contenders_is_exact_zero_tie():
    s = _sample()
    sc = E.random_scores(s, seed=3) + E.perfect_scores(s)
    p = E.paired_difference(s, sc, sc, k=5000, reps=300)
    assert p.diff == 0 and p.lo == 0 and p.hi == 0
    assert p.verdict == "tie"


def test_paired_perfect_beats_inverted():
    s = _sample()
    p = E.paired_difference(s, E.perfect_scores(s), -E.perfect_scores(s), k=5000, reps=300)
    assert p.diff == pytest.approx(1.0)
    assert p.lo > 0
    assert p.verdict == "A"
    q = E.paired_difference(s, -E.perfect_scores(s), E.perfect_scores(s), k=5000, reps=300)
    assert q.verdict == "B" and q.hi < 0


def test_paired_is_seeded_and_point_matches_recall_difference():
    s = _sample()
    a = E.random_scores(s, seed=1) + E.perfect_scores(s)
    b = E.random_scores(s, seed=2)
    p1 = E.paired_difference(s, a, b, k=5000, reps=200, seed=9)
    p2 = E.paired_difference(s, a, b, k=5000, reps=200, seed=9)
    assert p1 == p2
    assert p1.diff == pytest.approx(E.recall_at_k(s, a, k=5000) - E.recall_at_k(s, b, k=5000))
    assert p1.lo <= p1.diff <= p1.hi


def test_paired_mean_over_seeds():
    s = _sample()
    runs = np.stack([E.random_scores(s, seed=i) + E.perfect_scores(s) for i in range(3)])
    b = E.random_scores(s, seed=99)
    p = E.paired_difference(s, runs, b, k=5000, reps=200)
    mean_point = np.mean([E.recall_at_k(s, r, k=5000) for r in runs])
    assert p.diff == pytest.approx(mean_point - E.recall_at_k(s, b, k=5000))


def test_paired_interval_narrower_than_overlap_rule():
    """Two strongly correlated rankings: overlapping single intervals, yet a clear
    paired verdict, which is why the rule changed."""
    s = _sample()
    base = E.random_scores(s, seed=4) + 0.3 * E.perfect_scores(s)
    better = base + 0.1 * E.perfect_scores(s)
    ea = E.bootstrap_recall(s, better, k=5000, reps=300)
    eb = E.bootstrap_recall(s, base, k=5000, reps=300)
    p = E.paired_difference(s, better, base, k=5000, reps=300)
    assert ea.lo < eb.hi  # the original rule calls it a tie
    assert p.verdict == "A"  # the paired rule does not
    assert p.hi - p.lo < min(ea.hi - ea.lo, eb.hi - eb.lo)


def test_paired_rejects_length_mismatch():
    s = _sample()
    with pytest.raises(ValueError):
        E.paired_difference(s, np.zeros(len(s)), np.zeros(len(s) - 1), reps=10)


# ------------------------------------------------ bulk what-if


def _bulk_qrels(rel_bulk: int):
    # pooled stratum 100: 10 rows all judged, 5 relevant; bulk: 1000 rows, 100 judged.
    docids = [f"p{i:02d}" for i in range(10)] + [f"z{i:04d}" for i in range(1000)]
    strata = [100] * 10 + [1000000] * 1000
    labels = [1] * 5 + [0] * 5 + [1] * rel_bulk + [0] * (100 - rel_bulk) + [-1] * 900
    return pd.DataFrame({"topic": 206, "docid": docids, "stratum": strata, "label": labels})


def test_bulk_bound_is_rule_of_three_at_zero():
    s = E.build_sample(_bulk_qrels(0), exclude=set())
    w = E.bulk_what_if(s, E.perfect_scores(s), k=5)
    assert w["n_bulk"] == 100 and w["r_bulk"] == 0
    assert w["p_upper"] == pytest.approx(1 - 0.05 ** (1 / 100))
    assert w["p_upper"] == pytest.approx(3 / 100, rel=0.02)  # the rule of three is the approximation
    assert w["N_bulk"] == pytest.approx(1000.0)
    assert w["U"] == pytest.approx(w["p_upper"] * 1000)


def test_bulk_what_if_hand_computed():
    s = E.build_sample(_bulk_qrels(0), exclude=set())
    # The perfect ranking puts the 5 pooled relevant first; k=5 holds none of the bulk.
    w = E.bulk_what_if(s, E.perfect_scores(s), k=5)
    assert w["bulk_share_in_top_k"] == 0.0
    assert w["recall"] == pytest.approx(5 / (5 + w["U"]))
    # A ranking that reads bulk first: k=505 covers 50 bulk docs of weight 10 = half the bulk weight.
    sc = np.where(s.stratum == 1000000, 1.0, 0.0)
    w2 = E.bulk_what_if(s, sc, k=505)
    assert w2["bulk_share_in_top_k"] == pytest.approx(0.5)
    assert w2["recall"] == pytest.approx((0 + w2["U"] * 0.5) / (5 + w2["U"]))


def test_bulk_bound_with_one_relevant_is_clopper_pearson():
    from scipy.stats import beta

    s = E.build_sample(_bulk_qrels(1), exclude=set())
    w = E.bulk_what_if(s, E.perfect_scores(s), k=5)
    assert w["r_bulk"] == 1
    assert w["p_upper"] == pytest.approx(beta.ppf(0.95, 2, 99))
    assert w["p_upper"] > 1 / 100


def test_paired_verdict_comes_from_the_interval_not_the_point():
    """A nonzero point whose interval straddles 0 is a tie (Amendment 1's rule)."""
    s = _sample()
    seen = 0
    for i in range(20):
        p = E.paired_difference(s, E.random_scores(s, seed=100 + i), E.random_scores(s, seed=200 + i), k=5000, reps=200)
        assert p.verdict == ("A" if p.lo > 0 else "B" if p.hi < 0 else "tie")
        if p.diff != 0 and p.lo < 0 < p.hi:
            assert p.verdict == "tie"
            seen += 1
    assert seen > 0  # the case this test exists for did occur
