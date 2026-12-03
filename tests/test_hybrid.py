"""Contender 5: the hybrid's bands and its ranking (no model calls, no real data)."""

from __future__ import annotations

import json

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from cull import hybrid as H


def test_bands_are_the_frozen_numbers():
    assert H.BAND_SIZES == {"5pct": 34_280, "10pct": 68_559}
    assert H.BANDS["5pct"] == (2_861, 37_140)  # 17,140 ranks each side of the cut at 20,000
    assert 20_000 - 2_861 + 1 == 17_140 and 37_140 - 20_000 == 17_140
    assert H.BANDS["10pct"] == (1, 68_559)  # clipped at rank 1


@settings(max_examples=150, deadline=None)
@given(st.integers(0, 10_000), st.integers(1, 40), st.integers(1, 40))
def test_hybrid_scores_restrict_the_full_hybrid_ranking(seed, lo, width):
    rng = np.random.default_rng(seed)
    n = 120
    hi = min(n, lo + width)
    lk_full = rng.integers(0, 101, size=n).astype(float)  # Claude's likelihood for every document
    # The full hybrid ranking over ranks 1..n: above the band, then the band by likelihood desc, ties by rank, then below.
    ranks = np.arange(1, n + 1)
    band = [r for r in ranks if lo <= r <= hi]
    full = [r for r in ranks if r < lo] + sorted(band, key=lambda r: (-lk_full[r - 1], r)) + [r for r in ranks if r > hi]
    sample = np.sort(rng.choice(ranks, size=40, replace=False))
    s = H.hybrid_scores(sample, lk_full[sample - 1], (lo, hi), n=n)
    got = list(sample[np.argsort(-s, kind="stable")])
    want = [r for r in full if r in set(sample)]
    assert got == want


def test_band_documents_need_a_likelihood():
    with pytest.raises(ValueError):
        H.hybrid_scores(np.array([5, 50]), np.array([np.nan, 1.0]), (1, 10), n=100)
    H.hybrid_scores(np.array([5, 50]), np.array([3.0, np.nan]), (1, 10), n=100)  # outside the band: unused


def test_linear_ranks_break_ties_by_docid():
    r = H.linear_ranks(np.array([0.5, 0.9, 0.5]), np.array(["b", "c", "a"], dtype=object))
    assert r.tolist() == [3, 1, 2]


def test_freeze_writes_once_and_checks(tmp_path):
    p = tmp_path / "bands.json"
    with pytest.raises(RuntimeError):
        H.check_frozen(p)
    h = H.freeze_config(p)
    assert H.check_frozen(p) == h
    d = json.loads(p.read_text())
    d["config"]["bands"]["5pct"]["ranks"] = [1, 2]
    p.write_text(json.dumps(d))
    with pytest.raises(RuntimeError):
        H.check_frozen(p)


def test_seed_documents_are_left_out_of_the_linear_ranking():
    r = H.linear_ranks(np.array([0.9, 0.8, 0.7, 0.6]), np.array(["a", "s", "b", "c"], dtype=object), exclude=frozenset({"s"}))
    assert r.tolist() == [1, 0, 2, 3]
