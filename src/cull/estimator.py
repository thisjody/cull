"""Recall at a fixed reading budget, estimated from the track's stratified sample.

TREC 2010 judged a stratified sample of each topic's 685,592 documents. A judged
document in stratum s stands for N_s / n_s documents (N_s rows in the stratum, n_s
of them judged). A contender scores only the judged documents (minus the topic's
seed documents); this module turns those scores into an estimate of the recall
the contender would reach if it ranked the whole collection and a reviewer read
its top k.

For a contender's scores over the scored set:
  R_hat         = sum(w * rel)                       (estimated relevant documents)
  est_rank(d)   = sum of w over scored docs ordered at or before d
  recall@k      = sum(w * rel for docs with est_rank <= k) / R_hat, in [0, 1]

est_rank is compared with k(1 + TIE_RTOL), so an exact tie with k counts as inside
whichever way floating point rounds it, in every path below.

Order is by score descending, ties broken by docid ascending, the same rule the
full-collection run file uses, so the sample order is the restriction of the full
ranking to the sample.

Intervals: a stratified bootstrap. Within each stratum the scored documents are
resampled with replacement (same count), each keeping its weight; the 2.5th and
97.5th percentiles of recall@k over the replicates form the 95% interval.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

K_DEFAULT = 20_000
REPS_DEFAULT = 2000
SEED_DEFAULT = 0
LEVEL_DEFAULT = 0.95


@dataclass(frozen=True)
class Sample:
    """One topic's scored set: judged documents, minus excluded (seed) documents."""

    topic: int
    docids: np.ndarray  # str, sorted ascending
    stratum: np.ndarray  # int
    rel: np.ndarray  # int 0/1
    weight: np.ndarray  # float, N_s / n_s
    n_excluded: int  # judged documents removed because they are seed documents

    def __len__(self) -> int:
        return len(self.docids)

    @property
    def r_hat(self) -> float:
        return float(np.sum(self.weight * self.rel))

    @property
    def population_hat(self) -> float:
        return float(np.sum(self.weight))


def stratum_weights(qrels_topic: pd.DataFrame) -> dict[int, float]:
    """{stratum: rows in stratum / judged rows in stratum} for one topic's qrels."""
    g = qrels_topic.groupby("stratum")["label"]
    rows = g.size()
    judged = g.apply(lambda x: int((x >= 0).sum()))
    out = {}
    for s in rows.index:
        if judged[s] > 0:
            out[int(s)] = float(rows[s]) / float(judged[s])
    return out


def build_sample(qrels_topic: pd.DataFrame, exclude: frozenset[str] | set[str]) -> Sample:
    """Scored set for one topic: judged rows (label 0/1) whose docid is not in `exclude`.

    Weights come from the full judged sample (the design the assessors drew);
    excluded documents are then dropped. With the original weights, the sum over
    the remaining documents is an unbiased estimate over the non-excluded part of
    the collection (domain estimation under stratified sampling).
    """
    topics = qrels_topic["topic"].unique()
    if len(topics) != 1:
        raise ValueError("build_sample takes one topic's qrels")
    w = stratum_weights(qrels_topic)
    judged = qrels_topic[qrels_topic["label"] >= 0]
    keep = ~judged["docid"].isin(exclude)
    s = judged[keep].sort_values("docid")
    return Sample(
        topic=int(topics[0]),
        docids=s["docid"].to_numpy(dtype=object),
        stratum=s["stratum"].to_numpy(dtype=np.int64),
        rel=s["label"].to_numpy(dtype=np.int64),
        weight=s["stratum"].map(w).to_numpy(dtype=np.float64),
        n_excluded=int((~keep).sum()),
    )


def rank_order(scores: np.ndarray, docids: np.ndarray) -> np.ndarray:
    """Indices ordering by score descending, ties by docid ascending."""
    scores = np.asarray(scores, dtype=np.float64)
    if np.isnan(scores).any():
        raise ValueError("scores contain NaN")
    # lexsort sorts by the last key first.
    return np.lexsort((np.asarray(docids, dtype=str), -scores))


# An estimated rank counts as inside the budget when it is at most k(1 + TIE_RTOL). Ranks are
# sums of rational weights taken in floating point, so a rank that equals k exactly can round
# to either side of it; the slack puts exact ties inside, as exact arithmetic would. Every
# path (point estimate, single bootstrap, paired bootstrap, what-if) compares through
# _copies_inside, so they agree on every resample.
TIE_RTOL = 1e-12


def _budget(k: float) -> float:
    return k + TIE_RTOL * max(abs(k), 1.0)


def _copies_inside(w_sorted: np.ndarray, counts: np.ndarray, k: float) -> np.ndarray:
    """Copies of each document inside the budget; documents in ranked order, counts[r, i] copies.

    Copy j (1-based) of document i sits at estimated rank prev_i + j * w_i, where prev_i is
    the weight of every copy ranked before it, so the copies inside number
    clip(floor((budget - prev_i) / w_i), 0, c_i)."""
    wc = counts * w_sorted
    prev = np.cumsum(wc, axis=-1) - wc
    return np.clip(np.floor((_budget(k) - prev) / w_sorted), 0, counts)


def _recall_counts(w_sorted: np.ndarray, rel_sorted: np.ndarray, counts: np.ndarray, k: float) -> np.ndarray:
    """recall@k per resample row (documents in ranked order, counts[r, i] copies of doc i),
    clamped to [0, 1]; NaN for a row with no relevant copy."""
    counts = np.atleast_2d(np.asarray(counts, dtype=np.float64))
    inside = _copies_inside(w_sorted, counts, k)
    found = (inside * (w_sorted * rel_sorted)).sum(axis=1)
    r_hat = (counts * w_sorted * rel_sorted).sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        r = np.where(r_hat > 0, found / np.where(r_hat > 0, r_hat, 1.0), np.nan)
    return np.clip(r, 0.0, 1.0)  # a sum over a sum taken in another order can land one ulp above 1


def _recall_sorted(w_sorted: np.ndarray, rel_sorted: np.ndarray, k: float) -> float:
    """recall@k of an expanded ranking, one copy per entry (used by tests as a brute force)."""
    w_sorted = np.asarray(w_sorted, dtype=np.float64)
    rel_sorted = np.asarray(rel_sorted)
    return float(_recall_counts(w_sorted, rel_sorted, np.ones((1, len(w_sorted))), k)[0])


def recall_at_k(sample: Sample, scores: np.ndarray, k: float = K_DEFAULT) -> float:
    """Point estimate of recall@k for a contender's scores over `sample` (same order)."""
    scores = np.asarray(scores)
    if len(scores) != len(sample):
        raise ValueError("one score per document in the sample")
    o = rank_order(scores, sample.docids)
    return float(_recall_counts(sample.weight[o], sample.rel[o], np.ones((1, len(o))), k)[0])


@dataclass(frozen=True)
class Estimate:
    topic: int
    k: float
    recall: float
    lo: float
    hi: float
    r_hat: float
    n_scored: int
    reps: int
    seed: int

    def as_dict(self) -> dict:
        return dict(self.__dict__)


def bootstrap_recall(
    sample: Sample,
    scores: np.ndarray,
    k: float = K_DEFAULT,
    reps: int = REPS_DEFAULT,
    seed: int = SEED_DEFAULT,
    level: float = LEVEL_DEFAULT,
) -> Estimate:
    """recall@k with a seeded stratified-bootstrap interval."""
    scores = np.asarray(scores)
    if len(scores) != len(sample):
        raise ValueError("one score per document in the sample")
    o = rank_order(scores, sample.docids)
    w = sample.weight[o]
    rel = sample.rel[o]
    strat = sample.stratum[o]
    n = len(o)
    point = float(_recall_counts(w, rel, np.ones((1, n)), k)[0])

    rng = np.random.default_rng(seed)
    positions_by_stratum = [np.flatnonzero(strat == s) for s in np.unique(strat)]
    vals = np.empty(reps)
    for r in range(reps):
        idx = np.concatenate(
            [p[rng.integers(0, len(p), size=len(p))] for p in positions_by_stratum]
        )
        # The resample as copy counts per position in the ranked order (a document's copies
        # are adjacent), through the same arithmetic as the paired bootstrap.
        counts = np.bincount(idx, minlength=n).astype(np.float64)[None, :]
        vals[r] = _recall_counts(w, rel, counts, k)[0]
    vals = vals[~np.isnan(vals)]
    a = (1 - level) / 2
    lo, hi = (np.quantile(vals, [a, 1 - a]) if len(vals) else (float("nan"), float("nan")))
    return Estimate(
        topic=sample.topic,
        k=k,
        recall=point,
        lo=float(lo),
        hi=float(hi),
        r_hat=sample.r_hat,
        n_scored=len(sample),
        reps=reps,
        seed=seed,
    )


def perfect_scores(sample: Sample) -> np.ndarray:
    """Fake contender: judged relevant documents first."""
    return sample.rel.astype(np.float64)


def random_scores(sample: Sample, seed: int = 0) -> np.ndarray:
    """Fake contender: uniform random scores."""
    return np.random.default_rng(seed).random(len(sample))


# ---------------------------------------------------------------- Amendment 1
#
# PREREGISTRATION.md, Amendment 1 (2026-12-02): A beats B when the 95% interval
# of the paired difference recall_A - recall_B, bootstrapped on the same
# resamples, excludes 0; plus a bulk "what if" row.
#
# A resample is drawn once, as the number of copies of each scored document
# (stratified: each stratum's documents resampled with replacement, same count),
# and then ranked by each contender. In a contender's ranked order a document
# with c copies occupies c adjacent positions, exactly as in bootstrap_recall's
# sorted expansion, so recall is computed from the copy counts directly.

BULK_STRATUM = 1_000_000


def resample_counts(stratum: np.ndarray, reps: int, rng: np.random.Generator) -> np.ndarray:
    """(reps, n) copy counts: within each stratum, n_s draws with replacement."""
    stratum = np.asarray(stratum)
    out = np.zeros((reps, len(stratum)), dtype=np.float64)
    for s in np.unique(stratum):
        pos = np.flatnonzero(stratum == s)
        m = len(pos)
        draws = rng.integers(0, m, size=(reps, m)) + (np.arange(reps)[:, None] * m)
        out[:, pos] = np.bincount(draws.ravel(), minlength=reps * m).reshape(reps, m)
    return out


def replicate_recalls(sample: Sample, scores: np.ndarray, counts: np.ndarray, k: float = K_DEFAULT) -> np.ndarray:
    """recall@k of one contender on each resample in `counts` (columns in sample order)."""
    scores = np.asarray(scores)
    if len(scores) != len(sample):
        raise ValueError("one score per document in the sample")
    o = rank_order(scores, sample.docids)
    return _recall_counts(sample.weight[o], sample.rel[o], counts[:, o], k)


@dataclass(frozen=True)
class Paired:
    topic: int
    k: float
    diff: float  # point estimate of recall_A - recall_B
    lo: float
    hi: float
    verdict: str  # "A" (A beats B), "B" (B beats A) or "tie"
    reps: int
    reps_used: int  # replicates with at least one relevant document
    seed: int

    def as_dict(self) -> dict:
        return dict(self.__dict__)


def _as_runs(scores, n: int) -> np.ndarray:
    a = np.asarray(scores, dtype=np.float64)
    if a.ndim == 1:
        a = a[None, :]
    if a.ndim != 2 or a.shape[1] != n:
        raise ValueError("one score per document in the sample")
    return a


def paired_difference(
    sample: Sample,
    scores_a,
    scores_b,
    k: float = K_DEFAULT,
    reps: int = REPS_DEFAULT,
    seed: int = SEED_DEFAULT,
    level: float = LEVEL_DEFAULT,
) -> Paired:
    """Paired-bootstrap interval of recall_A@k - recall_B@k on the same resamples.

    `scores_a` (or `scores_b`) may be a 2-D array of several runs (e.g. training
    seeds); that side's recall is then the mean over runs, per resample.
    """
    a = _as_runs(scores_a, len(sample))
    b = _as_runs(scores_b, len(sample))
    point = float(np.mean([recall_at_k(sample, r, k) for r in a]) - np.mean([recall_at_k(sample, r, k) for r in b]))
    counts = resample_counts(sample.stratum, reps, np.random.default_rng(seed))
    ra = np.mean([replicate_recalls(sample, r, counts, k) for r in a], axis=0)
    rb = np.mean([replicate_recalls(sample, r, counts, k) for r in b], axis=0)
    d = ra - rb
    d = d[~np.isnan(d)]
    q = (1 - level) / 2
    lo, hi = (np.quantile(d, [q, 1 - q]) if len(d) else (float("nan"), float("nan")))
    verdict = "A" if lo > 0 else "B" if hi < 0 else "tie"
    return Paired(sample.topic, k, point, float(lo), float(hi), verdict, reps, int(len(d)), seed)


def bulk_what_if(sample: Sample, scores: np.ndarray, k: float = K_DEFAULT, level: float = LEVEL_DEFAULT, bulk: int = BULK_STRATUM) -> dict:
    """Recall@k if the bulk stratum held its one-sided upper bound of relevant documents.

    The bound is the exact one-sided Clopper-Pearson bound on the bulk's relevant
    share (the rule of three, about 3/n, when none were judged relevant), times the
    bulk's estimated population. Those documents replace the bulk's sample
    estimate and are spread in proportion to weight, so the contender finds the
    share of the bulk's weight it ranks at estimated rank <= k.
    """
    from scipy.stats import beta

    scores = np.asarray(scores)
    if len(scores) != len(sample):
        raise ValueError("one score per document in the sample")
    o = rank_order(scores, sample.docids)
    w, rel, strat = sample.weight[o], sample.rel[o], sample.stratum[o]
    inside = _copies_inside(w, np.ones(len(w)), k) >= 1
    is_bulk = strat == bulk
    n_b = int(is_bulk.sum())
    r_b = int(rel[is_bulk].sum())
    big_n = float(w[is_bulk].sum())
    p_u = float(beta.ppf(level, r_b + 1, n_b - r_b)) if n_b > r_b else 1.0
    u = p_u * big_n
    share = float(w[is_bulk & inside].sum() / big_n) if big_n > 0 else 0.0
    found_out = float(np.sum((w * rel)[inside & ~is_bulk]))
    r_out = float(np.sum((w * rel)[~is_bulk]))
    denom = r_out + u
    return {
        "topic": sample.topic,
        "k": k,
        "n_bulk": n_b,
        "r_bulk": r_b,
        "N_bulk": big_n,
        "p_upper": p_u,
        "U": u,
        "bulk_share_in_top_k": share,
        "recall": min(1.0, (found_out + u * share) / denom) if denom > 0 else float("nan"),
        "recall_as_estimated": recall_at_k(sample, scores, k),
    }
