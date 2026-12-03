"""Contender 5: the hybrid. The linear model ranks the whole collection; Claude re-orders a band.

Design (Jody, 2026-12-02, decision 3):
- The band is a run of ranks in the linear model's ranking of the collection
  (score descending, ties by docid ascending), placed around the 20,000 cut.
  The request's seed documents are left out of that ranking, as they are out of
  the estimator's population (clarified 2026-12-03, before any test judgment).
- Headline, 5% of the collection: 34,280 documents (685,592 x 0.05, rounded),
  centred on the cut, so 17,140 ranks on each side of it: ranks 2,861 to
  37,140 inclusive.
- A 10% row: 68,559 documents. Centred on the cut it would run past rank 1, so
  it is clipped to ranks 1 to 68,559.
- Inside the band, documents are ordered by Claude's likelihood (descending),
  ties broken by the linear order; outside it, the linear order stands.
- Claude's judgments are Claude-alone's judgments of the scored test sample, so
  the hybrid makes no extra calls. Its Claude cost is the band's size times
  Claude's cost per document.

Both bands are written to a hashed config (`freeze_config`) before any test
judgment exists; the test run refuses to start without it.

The estimator works on the scored sample, so the hybrid's ranking is expressed
as a score for each sampled document whose order equals the full ranking
restricted to the sample: the band is a contiguous run of linear ranks, so a
sampled document's place depends only on its own linear rank and likelihood.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

from cull import data as D
from cull import estimator as E

N = D.N_COLLECTION
CUT = E.K_DEFAULT


def centred_band(size: int, cut: int = CUT, n: int = N) -> tuple[int, int]:
    """Inclusive 1-based ranks [lo, hi] holding `size` documents, size/2 on each side of the
    cut (between ranks cut and cut+1), clipped to rank 1 (and shifted to keep the size)."""
    below = size // 2
    lo = cut - below + 1
    hi = lo + size - 1
    if lo < 1:
        lo, hi = 1, size
    if hi > n:
        lo, hi = n - size + 1, n
    return lo, hi


BAND_SIZES = {"5pct": round(0.05 * N), "10pct": round(0.10 * N)}
BANDS = {name: centred_band(size) for name, size in BAND_SIZES.items()}


def config() -> dict:
    return {
        "linear_ranking": "linear scores over the collection minus the request's seed documents, descending, ties by docid ascending",
        "cut": CUT,
        "collection": N,
        "bands": {k: {"size": BAND_SIZES[k], "ranks": list(v)} for k, v in BANDS.items()},
        "inside_band": "Claude likelihood descending, ties by linear rank",
        "outside_band": "linear rank",
        "claude_judgments": "Claude-alone's judgments of the scored test sample (no extra calls)",
    }


def config_hash(cfg: dict) -> str:
    return hashlib.sha256(json.dumps(cfg, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def freeze_config(path) -> str:
    """Write the band config once; later calls check it is unchanged. Returns its hash."""
    p = Path(path)
    cfg = config()
    h = config_hash(cfg)
    if p.exists():
        stored = json.loads(p.read_text())
        if stored.get("hash") != h or config_hash(stored.get("config", {})) != h:
            raise RuntimeError("the frozen hybrid config differs from this code's")
        return h
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"config": cfg, "hash": h}, sort_keys=True, indent=2))
    return h


def check_frozen(path) -> str:
    p = Path(path)
    if not p.exists():
        raise RuntimeError("hybrid bands are not frozen: run `cull hybrid-freeze` before any test judgment")
    return freeze_config(p)


def linear_ranks(scores: np.ndarray, docids: np.ndarray, exclude=frozenset()) -> np.ndarray:
    """1-based rank of every document in a full-collection ranking (score desc, docid asc).

    Documents in `exclude` (the request's seed documents) are left out of the ranking and
    get rank 0: the estimator's population, and so its 20,000 cut, is the non-seed
    collection, and the bands are placed in that ranking."""
    docids = np.asarray(docids, dtype=object)
    keep = np.array([d not in exclude for d in docids], dtype=bool)
    ranks = np.zeros(len(docids), dtype=np.int64)
    ranks[keep] = _ranks(np.asarray(scores)[keep], docids[keep])
    return ranks


def _ranks(scores: np.ndarray, docids: np.ndarray) -> np.ndarray:
    order = E.rank_order(scores, docids)
    ranks = np.empty(len(order), dtype=np.int64)
    ranks[order] = np.arange(1, len(order) + 1)
    return ranks


def hybrid_scores(lin_rank: np.ndarray, likelihood: np.ndarray, band: tuple[int, int], n: int = N) -> np.ndarray:
    """A score per sampled document whose descending order is the hybrid ranking restricted to
    the sample. `lin_rank` is each document's 1-based full-collection linear rank; `likelihood`
    is Claude's 0-100 (NaN allowed outside the band, where it is not used)."""
    lin_rank = np.asarray(lin_rank, dtype=np.float64)
    lk = np.asarray(likelihood, dtype=np.float64)
    lo, hi = band
    inside = (lin_rank >= lo) & (lin_rank <= hi)
    if np.isnan(lk[inside]).any():
        raise ValueError("every sampled document inside the band needs a Claude likelihood")
    tie = (n - lin_rank) / (n + 1)  # in [0, 1): higher for a better linear rank
    s = np.where(lin_rank < lo, 3e6 + tie, np.where(inside, 2e6 + np.nan_to_num(lk) * 1000 + tie, 1e6 + tie))
    return s
