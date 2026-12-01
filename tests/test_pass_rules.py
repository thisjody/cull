"""Step-4 pass rules on the real judgments. Written before any scoring run.

These need the downloaded data (set CULL_DATA); they are skipped otherwise.

(a) Perfect fake (judged relevant documents first): recall@20k >= 0.99 on every topic.
(b) Random fake: 20000/685592 (about 0.029) lies inside its 95% bootstrap interval
    on every topic.
(c) NIST cross-check. BM25 ranks all 685,592 documents; that run goes through
    NIST's dolegal10eval, which reports recall@20k from the true ranks. Our
    weighted-sample estimate for the same BM25 scores, over the same population
    (all judged documents, no seed exclusion), must agree:

        TOLERANCE: on every topic, NIST's recall@20k lies inside our 95%
        bootstrap interval, AND |NIST - ours| <= 0.10.

    The interval is the primary rule: our estimator differs from NIST's only in
    estimating each document's rank from the sample instead of knowing it, and
    the bootstrap carries that rank noise. The 0.10 cap stops a very wide
    interval from passing a large disagreement. If (c) fails, stop and report;
    the estimator is not adjusted to fit.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from cull import data as D
from cull import estimator as E

pytestmark = pytest.mark.data

CROSSCHECK_MAX_ABS_DIFF = 0.10
PERFECT_MIN = 0.99
RANDOM_EXPECTED = E.K_DEFAULT / D.N_COLLECTION


def _data() -> Path:
    d = os.environ.get("CULL_DATA")
    if not d or not (Path(d) / "raw" / "qrels.t10legallearn").exists():
        pytest.skip("CULL_DATA with downloaded judgments not available")
    return Path(d)


@pytest.fixture(scope="module")
def samples():
    d = _data()
    qrels = D.read_qrels(d / "raw" / "qrels.t10legallearn")
    seed = D.read_seed(d / "raw" / "seed.csv")
    return {t: E.build_sample(qrels[qrels["topic"] == t], D.seed_ids(seed, t)) for t in D.TOPICS}


@pytest.mark.parametrize("topic", D.TOPICS)
def test_a_perfect_fake_near_one(samples, topic):
    e = E.bootstrap_recall(samples[topic], E.perfect_scores(samples[topic]))
    assert e.recall >= PERFECT_MIN


@pytest.mark.parametrize("topic", D.TOPICS)
def test_b_random_fake_near_chance(samples, topic):
    e = E.bootstrap_recall(samples[topic], E.random_scores(samples[topic], seed=0))
    assert e.lo <= RANDOM_EXPECTED <= e.hi


@pytest.mark.parametrize("topic", D.TOPICS)
def test_b2_posthoc_random_fake_unbiased_over_draws(samples, topic):
    """POST-HOC (added 2026-12-01 after rule (b) failed on 201 and 202 with seed 0).

    Rule (b) as written tests one random ranking against its own bootstrap
    interval. That interval carries the sampling noise of the judged documents,
    not the randomness of the ranking, and recall of a random ranking is
    right-skewed here, so one draw can sit well below chance. This checks the
    claim (b) was meant to test: averaged over 1000 random rankings, recall@20k
    is within 0.005 of k / (estimated scored population). Rule (b) is kept as
    written and reported as failed.
    """
    import numpy as np

    s = samples[topic]
    r = np.mean([E.recall_at_k(s, E.random_scores(s, seed=i)) for i in range(1000)])
    assert abs(r - E.K_DEFAULT / s.population_hat) <= 0.005


@pytest.mark.parametrize("topic", D.TOPICS)
def test_c_nist_crosscheck(topic):
    path = _data() / "results" / "nist_check.json"
    if not path.exists():
        pytest.skip("run `cull bm25` first")
    c = json.loads(path.read_text())[str(topic)]
    nist = c["nist_recall_at_20k"]
    ours = c["ours_all_judged"]
    assert c["nist_n_ranked"] == D.N_COLLECTION
    assert ours["lo"] <= nist <= ours["hi"]
    assert abs(nist - ours["recall"]) <= CROSSCHECK_MAX_ABS_DIFF
