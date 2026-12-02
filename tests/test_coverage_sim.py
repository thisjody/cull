"""Amendment 1 (iii): the synthetic-lake coverage simulation, on a small lake."""

from __future__ import annotations

import pytest

from cull import coverage_sim as C

SMALL = C.Structure(
    topic=206,
    rows={100: 200, 1000: 1000, 10000: 4000, 1000000: 20000},
    judged={100: 200, 1000: 200, 10000: 200, 1000000: 200},
    relevant={100: 60, 1000: 20, 10000: 4, 1000000: 0},
)


def test_bulk_rates_are_observed_half_bound_and_bound():
    r = SMALL.bulk_rates()
    assert r["observed"] == 0
    assert r["bound"] == pytest.approx(1 - 0.05 ** (1 / 200))
    assert r["half_bound"] == pytest.approx(r["bound"] / 2)


def test_simulate_is_seeded_and_reports_rates():
    a = C.simulate(SMALL, 0.002, sims=12, seed=5, k=800, reps=100)
    b = C.simulate(SMALL, 0.002, sims=12, seed=5, k=800, reps=100)
    assert a == b
    assert set(a["coverage"]) == {"2010-shaped", "unpooled", "paired"}
    assert all(0.0 <= v <= 1.0 for v in a["coverage"].values())
    assert a["sims_used"] <= 12


def test_coverage_high_when_bulk_is_well_sampled():
    # Judging half of every stratum: the estimator should cover the truth most of the time.
    st = C.Structure(
        topic=206,
        rows={100: 200, 1000: 800, 10000: 1600, 1000000: 3000},
        judged={100: 200, 1000: 400, 10000: 800, 1000000: 1500},
        relevant={100: 60, 1000: 80, 10000: 40, 1000000: 30},
    )
    r = C.simulate(st, 0.02, sims=40, seed=1, k=400, reps=200)
    assert r["coverage"]["unpooled"] >= 0.8
    assert r["coverage"]["2010-shaped"] >= 0.8
