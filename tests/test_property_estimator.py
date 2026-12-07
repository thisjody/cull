"""Property tests of the core invariant: the weighted-sample recall estimator (Hypothesis).

Every case builds a synthetic collection with KNOWN truth: strata, relevance and a
contender's score for every document, so the true recall@k of the full ranking is
computed by brute force (a plain Python sort, score descending, docid ascending).
The track's design is then imitated: within each stratum a fixed number of documents
is judged (drawn without replacement), and the estimator sees only those.

Properties (VERIFICATION_PLAN row c):
1. With every document judged, the estimate equals the brute-force truth exactly.
2. R_hat is unbiased for the collection's relevant count.
3. Over repeated stratified samples, the mean recall estimate is within 0.03 (plus
   five Monte Carlo standard errors) of the truth. As first written (any k, any
   lake) this does NOT hold; see VERIFICATION.md and the strict xfails below. The
   test here runs on a narrowed domain, chosen after those failures: budgets of at
   least 10 times the largest weight (kept off exact weight multiples, see the float
   tie below) and at least 40 relevant documents.
4. recall@k is in [0, 1] (to within 1e-12; the division can land one ulp above 1),
   or NaN when the sample holds no relevant document; it never decreases as k grows.
5. The paired difference's point is recall_A - recall_B; its interval is the
   percentile interval of recall_A - recall_B on the SAME resamples; its verdict comes
   from the interval; and each replicate's recall equals a brute-force expansion of
   that resample, except where a copy's estimated rank equals k exactly (strict xfail).

Known limits, pinned as strict xfails (each must keep failing):
- a budget below one judged document's weight finds nothing;
- with few relevant documents near the cut, the estimate is biased low;
- at an exact float tie of an estimated rank with k, the copy-count path (paired
  bootstrap) and the sorted path (single bootstrap) can disagree by one copy.

The counted gate run uses `--hypothesis-profile=gate` (2,000 examples per property).
The default profile keeps CI quick.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from cull import estimator as E

# The "gate" profile (2,000 examples) is registered in conftest.py; these settings leave
# max_examples to the loaded profile.
PROP = settings(deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large])

STRATA = (100, 1000, 10000, 1000000)
TOPIC = 206
ULP = 1e-12


@st.composite
def lakes(draw, min_frac=0.25, min_rel=5):
    """A synthetic collection: per stratum a size, a relevance rate and a judged fraction;
    a contender's scores (signal + noise, sometimes rounded to force ties). The collection
    holds at least 2 * min_rel documents and at least min_rel relevant ones."""
    n_strata = draw(st.integers(1, 4))
    strata = STRATA[:n_strata]
    lo = max(20, -(-2 * min_rel // n_strata))
    sizes = [draw(st.integers(lo, max(lo, 250))) for _ in strata]
    rates = [draw(st.floats(0.0, 0.6)) for _ in strata]
    fracs = [draw(st.floats(min_frac, 1.0)) for _ in strata]
    signal = draw(st.floats(0.0, 4.0))
    ties = draw(st.booleans())
    seed = draw(st.integers(0, 2**32 - 1))
    rng = np.random.default_rng(seed)
    rel = np.concatenate([(rng.random(n) < r).astype(np.int64) for n, r in zip(sizes, rates, strict=True)])
    if rel.sum() < min_rel:  # top up to the minimum number of relevant documents
        idx = rng.choice(np.flatnonzero(rel == 0), size=min_rel - int(rel.sum()), replace=False)
        rel[idx] = 1
    stratum = np.concatenate([np.full(n, s, dtype=np.int64) for n, s in zip(sizes, strata, strict=True)])
    scores = signal * rel + rng.normal(size=len(rel))
    if ties:
        scores = np.round(scores, 1)
    docids = np.array([f"d{i:06d}" for i in range(len(rel))], dtype=object)  # unique, from a counter
    judged_n = {s: max(1, int(round(f * n))) for s, n, f in zip(strata, sizes, fracs, strict=True)}
    k = draw(st.floats(1.0, float(len(rel))))
    return dict(rel=rel, stratum=stratum, scores=scores, docids=docids, judged_n=judged_n, k=k, rng=rng)


def true_recall(lake, k):
    """Brute force: rank the whole collection, count relevant documents in the top k."""
    order = sorted(range(len(lake["rel"])), key=lambda i: (-lake["scores"][i], lake["docids"][i]))
    top = order[: int(np.floor(k))]
    return lake["rel"][top].sum() / lake["rel"].sum()


def draw_sample(lake, rng):
    """The track's design: within each stratum, judged_n[s] documents judged, without replacement."""
    label = np.full(len(lake["rel"]), -1, dtype=np.int64)
    for s, m in lake["judged_n"].items():
        pos = np.flatnonzero(lake["stratum"] == s)
        pick = rng.choice(pos, size=min(m, len(pos)), replace=False)
        label[pick] = lake["rel"][pick]
    q = pd.DataFrame({"topic": TOPIC, "docid": lake["docids"], "stratum": lake["stratum"], "label": label})
    s = E.build_sample(q, exclude=frozenset())
    score_of = dict(zip(lake["docids"], lake["scores"], strict=True))
    return s, np.array([score_of[d] for d in s.docids])


def full_judgment(lake):
    q = pd.DataFrame({"topic": TOPIC, "docid": lake["docids"], "stratum": lake["stratum"], "label": lake["rel"]})
    s = E.build_sample(q, exclude=frozenset())
    score_of = dict(zip(lake["docids"], lake["scores"], strict=True))
    return s, np.array([score_of[d] for d in s.docids])


def max_weight(lake):
    sizes = {s: int((lake["stratum"] == s).sum()) for s in lake["judged_n"]}
    return max(sizes[s] / min(m, sizes[s]) for s, m in lake["judged_n"].items())


MC = 200
BIAS_TOL = 0.03


def mean_estimate(lake, k):
    """recall@k and R_hat over MC stratified samples (NaN recalls dropped)."""
    rng = lake["rng"]
    vals = []
    r_hats = []
    for _ in range(MC):
        s, sc = draw_sample(lake, rng)
        r_hats.append(s.r_hat)
        v = E.recall_at_k(s, sc, k)
        if not np.isnan(v):
            vals.append(v)
    return np.array(vals), np.array(r_hats)


def within_tolerance(vals, truth):
    se = vals.std(ddof=1) / np.sqrt(len(vals))
    return abs(vals.mean() - truth) <= BIAS_TOL + 5 * se


# ---------------------------------------------------------------- 1. exact with full judgment


@PROP
@given(lakes())
def test_full_judgment_estimate_equals_brute_force_truth(lake):
    s, sc = full_judgment(lake)
    assert np.all(s.weight == 1.0)
    for k in (lake["k"], 1.0, float(len(lake["rel"]))):
        assert E.recall_at_k(s, sc, k) == pytest.approx(true_recall(lake, k), abs=1e-12)


# ---------------------------------------------------------------- 2. R_hat unbiased


@PROP
@given(lakes())
def test_r_hat_is_unbiased(lake):
    _, r_hats = mean_estimate(lake, lake["k"])
    se = np.std(r_hats, ddof=1) / np.sqrt(MC)
    assert abs(np.mean(r_hats) - lake["rel"].sum()) <= 5 * se + 1e-9


# ---------------------------------------------------------------- 3. recall unbiased within tolerance (narrowed)


@PROP
@given(lakes(min_rel=40))
def test_weighted_estimate_is_unbiased_within_tolerance_narrowed(lake):
    # Narrowed after the gate run found the two counterexamples pinned below: the budget
    # is at least 10 times the largest weight, and the collection holds at least 40
    # relevant documents. (Real use: k = 20,000, largest weight about 1,100, and R_hat
    # between about 860 and 5,400 per request.) The budget is kept half a document off
    # the lattice of weight multiples, where an estimated rank can equal k up to float
    # rounding (the exact-tie limit pinned below); a whole-number k = 20,000 against the
    # real, fractional weights is not on it.
    k = max(lake["k"], 10 * max_weight(lake)) + 0.5
    vals, _ = mean_estimate(lake, k)
    if len(vals) < MC // 2:
        return  # most samples held no relevant document: recall is undefined there
    assert within_tolerance(vals, true_recall(lake, k)), (vals.mean(), true_recall(lake, k))


def _lake(rel, n_judged, k):
    n = len(rel)
    return dict(rel=np.asarray(rel), stratum=np.full(n, 100), scores=-np.arange(float(n)),
                docids=np.array([f"d{i:06d}" for i in range(n)], dtype=object),
                judged_n={100: n_judged}, k=float(k), rng=np.random.default_rng(0))


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="known limit: a budget smaller than one judged document's weight finds nothing")
def test_known_limit_budget_below_one_weight():
    # 20 documents, half judged (weight 2); the top-ranked document is relevant; k = 1.
    lake = _lake([1, 1, 0, 0, 0, 1, 0, 0, 0, 1] + [0] * 10, 10, 1)
    vals, _ = mean_estimate(lake, 1.0)
    assert within_tolerance(vals, true_recall(lake, 1.0))


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="known limit: few relevant documents near the cut bias the estimate low")
def test_known_limit_few_relevant_near_the_cut():
    # 200 documents, half judged (weight 2); 5 relevant, one at true rank 20; k = 21 (> 10 weights).
    rel = np.zeros(200, dtype=np.int64)
    rel[[19, 60, 100, 140, 180]] = 1
    lake = _lake(rel, 100, 21)
    vals, _ = mean_estimate(lake, 21.0)
    assert within_tolerance(vals, true_recall(lake, 21.0)), (vals.mean(), true_recall(lake, 21.0))


# ---------------------------------------------------------------- 4. bounds and monotone in k


@PROP
@given(lakes(min_frac=0.05), st.lists(st.floats(0.0, 2000.0), min_size=2, max_size=12))
def test_recall_in_unit_interval_and_monotone_in_k(lake, ks):
    s, sc = draw_sample(lake, lake["rng"])
    ks = sorted(ks)
    vals = [E.recall_at_k(s, sc, k) for k in ks]
    if s.r_hat == 0:
        assert all(np.isnan(v) for v in vals)
        return
    for v in vals:
        assert -ULP <= v <= 1.0 + ULP
    for a, b in zip(vals, vals[1:]):
        assert b >= a - ULP
    # The bootstrap's interval obeys the same bounds.
    e = E.bootstrap_recall(s, sc, k=ks[-1], reps=20, seed=1)
    assert (-ULP <= e.lo <= e.hi <= 1.0 + ULP) or (np.isnan(e.lo) and np.isnan(e.hi))


# ---------------------------------------------------------------- 5. paired difference on identical resamples


def _expanded(sample, scores, count_row, k):
    """Brute force: expand the resample (count_row[i] copies of doc i), rank copies adjacent,
    recall@k; also whether some copy's estimated rank equals k to within 1e-9."""
    order = sorted(range(len(sample)), key=lambda i: (-scores[i], sample.docids[i]))
    idx = [i for i in order for _ in range(int(count_row[i]))]
    w = sample.weight[idx]
    rel = sample.rel[idx]
    r = float(np.sum(w * rel))
    est = np.cumsum(w)
    tie = bool(np.isclose(est, k, rtol=0, atol=1e-9).any())
    if r <= 0:
        return float("nan"), tie
    inside = est <= k
    return float(np.sum(w[inside] * rel[inside]) / r), tie


@PROP
@given(lakes(), st.integers(0, 10_000), st.floats(0.0, 3.0))
def test_paired_difference_is_the_difference_on_identical_resamples(lake, seed, mix):
    s, sc_a = draw_sample(lake, lake["rng"])
    if s.r_hat == 0:
        return
    sc_b = mix * sc_a + lake["rng"].normal(size=len(s))
    k = lake["k"]
    reps = 25
    p = E.paired_difference(s, sc_a, sc_b, k=k, reps=reps, seed=seed)
    assert p.diff == pytest.approx(E.recall_at_k(s, sc_a, k) - E.recall_at_k(s, sc_b, k), abs=1e-12)
    # The same resamples, drawn again from the same seed.
    counts = E.resample_counts(s.stratum, reps, np.random.default_rng(seed))
    ra = E.replicate_recalls(s, sc_a, counts, k)
    rb = E.replicate_recalls(s, sc_b, counts, k)
    # Each replicate's recall equals the brute-force expansion, except at an exact tie of an
    # estimated rank with k (the known limit pinned below).
    for r in range(reps):
        for got, sc in ((ra[r], sc_a), (rb[r], sc_b)):
            want, tie = _expanded(s, sc, counts[r], k)
            if np.isnan(want):
                assert np.isnan(got)
            elif not tie:
                assert got == pytest.approx(want, abs=1e-12)
    d = ra - rb
    d = d[~np.isnan(d)]
    assert p.reps_used == len(d)
    if len(d):
        lo, hi = np.quantile(d, [0.025, 0.975])
        assert p.lo == pytest.approx(lo, abs=1e-12) and p.hi == pytest.approx(hi, abs=1e-12)
    assert p.verdict == ("A" if p.lo > 0 else "B" if p.hi < 0 else "tie")  # the interval decides, not the point
    # A contender paired with itself differs by exactly zero on every resample.
    z = E.paired_difference(s, sc_a, sc_a, k=k, reps=reps, seed=seed)
    assert z.diff == 0 and (z.reps_used == 0 or (z.lo == 0 and z.hi == 0)) and z.verdict == "tie"


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="known limit: at an exact float tie of an estimated rank with k, copy counts drop one copy")
def test_known_limit_copy_counts_at_an_exact_tie_with_k():
    # Two copies of a weight-7/3 document, then three of a relevant weight-7/3 document; k = 7.
    # Sorted: the relevant document's first copy sits at estimated rank 7.0, inside the budget.
    w = np.array([7 / 3, 7 / 3])
    rel = np.array([0, 1])
    counts = np.array([[2.0, 3.0]])
    idx = np.repeat(np.arange(2), counts[0].astype(int))
    assert np.cumsum(w[idx])[2] == 7.0
    assert E._recall_counts(w, rel, counts, 7.0)[0] == pytest.approx(E._recall_sorted(w[idx], rel[idx], 7.0))
