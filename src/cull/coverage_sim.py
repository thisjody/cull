"""Amendment 1 (iii): how often the 95% intervals cover the truth on simulated lakes.

PREREGISTRATION.md fixes the design. Per request: the real stratum sizes and
judged counts; pooled strata relevant at their observed judged rate; the bulk at
one of three rates (observed, half the rule-(ii) bound, the bound). Each
simulated lake labels every document, draws the judged sample without
replacement, and scores every document with two ranking shapes:

    score = 2.0 * relevant + bonus(stratum) + Normal(0, 1)

with bonus 3, 2, 1, 0 for strata 100, 1,000, 10,000, 1,000,000 ("2010-shaped")
or 0 everywhere ("unpooled"). The truth is each shape's recall@k over the whole
lake. Reported: the share of lakes in which each single-contender interval holds
the true recall, and the paired-difference interval holds the true difference.
Nothing here reads document text; it uses stratum counts only.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from cull import estimator as E

SIGNAL = 2.0
BONUS_2010 = {100: 3.0, 1000: 2.0, 10000: 1.0, 1000000: 0.0}
SIMS_DEFAULT = 500
SEED_DEFAULT = 20261202
SHAPES = ("2010-shaped", "unpooled")


@dataclass(frozen=True)
class Structure:
    """One request's strata: rows, judged and judged-relevant counts per stratum."""

    topic: int
    rows: dict[int, int]
    judged: dict[int, int]
    relevant: dict[int, int]

    def pooled_rates(self) -> dict[int, float]:
        return {s: self.relevant[s] / self.judged[s] for s in self.rows if s != E.BULK_STRATUM}

    def bulk_rates(self, level: float = E.LEVEL_DEFAULT) -> dict[str, float]:
        from scipy.stats import beta

        n = self.judged[E.BULK_STRATUM]
        r = self.relevant[E.BULK_STRATUM]
        p_u = float(beta.ppf(level, r + 1, n - r))
        return {"observed": r / n, "half_bound": p_u / 2, "bound": p_u}


def _one_lake(st: Structure, bulk_rate: float, k: float, reps: int, rng: np.random.Generator) -> dict:
    strata = sorted(st.rows)
    rates = {**st.pooled_rates(), E.BULK_STRATUM: bulk_rate}
    sizes = np.array([st.rows[s] for s in strata])
    stratum = np.repeat(np.array(strata), sizes)
    p = np.repeat(np.array([rates[s] for s in strata]), sizes)
    rel = (rng.random(len(stratum)) < p).astype(np.int64)
    bonus = np.repeat(np.array([BONUS_2010[s] for s in strata]), sizes)
    full = {
        "2010-shaped": SIGNAL * rel + bonus + rng.standard_normal(len(rel)),
        "unpooled": SIGNAL * rel + rng.standard_normal(len(rel)),
    }
    r_total = rel.sum()
    kk = int(k)
    truth = {}
    for name, sc in full.items():
        top = np.argpartition(-sc, kk - 1)[:kk]
        truth[name] = float(rel[top].sum() / r_total) if r_total else float("nan")

    # Judged sample: the real judged count per stratum, without replacement.
    picks = []
    start = 0
    for s, n in zip(strata, sizes, strict=True):
        picks.append(start + rng.choice(n, size=st.judged[s], replace=False))
        start += n
    idx = np.sort(np.concatenate(picks))
    weight_of = {s: st.rows[s] / st.judged[s] for s in strata}
    sample = E.Sample(
        topic=st.topic,
        docids=np.array([f"{i:07d}" for i in idx], dtype=object),
        stratum=stratum[idx],
        rel=rel[idx],
        weight=np.array([weight_of[s] for s in stratum[idx]]),
        n_excluded=0,
    )
    out = {"truth": truth, "r_total": int(r_total)}
    if sample.r_hat <= 0:
        out["skipped"] = True
        return out
    cover = {}
    for name in SHAPES:
        e = E.bootstrap_recall(sample, full[name][idx], k=k, reps=reps, seed=int(rng.integers(2**31)))
        cover[name] = bool(e.lo <= truth[name] <= e.hi)
    pd_ = E.paired_difference(sample, full["2010-shaped"][idx], full["unpooled"][idx], k=k, reps=reps, seed=int(rng.integers(2**31)))
    true_diff = truth["2010-shaped"] - truth["unpooled"]
    cover["paired"] = bool(pd_.lo <= true_diff <= pd_.hi)
    out["cover"] = cover
    return out


def simulate(st: Structure, bulk_rate: float, sims: int = SIMS_DEFAULT, seed: int = SEED_DEFAULT, k: float = E.K_DEFAULT, reps: int = E.REPS_DEFAULT) -> dict:
    """Coverage rates over `sims` simulated lakes for one request and bulk rate."""
    rng = np.random.default_rng(seed)
    covered = {name: 0 for name in (*SHAPES, "paired")}
    used = 0
    truths = {name: [] for name in SHAPES}
    for _ in range(sims):
        r = _one_lake(st, bulk_rate, k, reps, rng)
        if r.get("skipped"):
            continue
        used += 1
        for name in covered:
            covered[name] += r["cover"][name]
        for name in SHAPES:
            truths[name].append(r["truth"][name])
    return {
        "topic": st.topic,
        "bulk_rate": bulk_rate,
        "sims": sims,
        "sims_used": used,
        "coverage": {name: (c / used if used else float("nan")) for name, c in covered.items()},
        "mean_true_recall": {name: float(np.mean(v)) if v else float("nan") for name, v in truths.items()},
    }
