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


def _sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.hexdigest()


def _read_record(p: Path) -> dict:
    try:
        stored = json.loads(p.read_text())
    except json.JSONDecodeError:
        raise RuntimeError("the frozen hybrid record is not valid JSON") from None
    if not isinstance(stored, dict):
        raise RuntimeError("the frozen hybrid record is not a JSON object")
    return stored


def freeze_config(path, qrels=None) -> str:
    """Write the band config once; later calls check it is unchanged. Returns its hash.

    With `qrels` (the judgments file), the record also holds its sha256, so the test phase
    can refuse to run against judgments other than the ones the bands were frozen with. A
    record frozen without that digest gains it here (cmd_hybrid_freeze allows that only
    before any test judgment); a record holding a different digest is refused."""
    p = Path(path)
    cfg = config()
    h = config_hash(cfg)
    if p.exists():
        stored = _read_record(p)
        if stored.get("hash") != h or config_hash(stored.get("config", {})) != h:
            raise RuntimeError("the frozen hybrid config differs from this code's")
        if qrels is not None:
            q = _sha256(qrels)
            if stored.get("qrels_sha256") is None:
                stored["qrels_sha256"] = q
                _write_atomic(p, json.dumps(stored, sort_keys=True, indent=2))
            elif stored["qrels_sha256"] != q:
                raise RuntimeError("the qrels file differs from the one the hybrid bands were frozen with")
        return h
    p.parent.mkdir(parents=True, exist_ok=True)
    rec = {"config": cfg, "hash": h}
    if qrels is not None:
        rec["qrels_sha256"] = _sha256(qrels)
    _write_atomic(p, json.dumps(rec, sort_keys=True, indent=2))
    return h


def _write_atomic(p: Path, text: str) -> None:
    import os

    tmp = p.with_name(f".{p.name}.tmp")
    with open(tmp, "w") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, p)
    fd = os.open(p.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def check_frozen(path, qrels=None, require_digest: bool = True) -> str:
    """The frozen config's hash, after checking it matches this code's bands. With `qrels`,
    also check the record's qrels sha256 against that file; a record frozen without one is
    refused, unless `require_digest` is False (scoring runs recorded before the digest existed)."""
    p = Path(path)
    if not p.exists():
        raise RuntimeError("hybrid bands are not frozen: run `cull hybrid-freeze` before any test judgment")
    stored = _read_record(p)
    h = config_hash(config())
    if stored.get("hash") != h or config_hash(stored.get("config", {})) != h:
        raise RuntimeError("the frozen hybrid config differs from this code's")
    if qrels is not None:
        want = stored.get("qrels_sha256")
        if want is None and require_digest:
            raise RuntimeError("the frozen hybrid record holds no qrels digest (frozen by an earlier version): "
                               "re-freeze with `cull hybrid-freeze`, which is allowed only before any test judgment")
        if want is not None and want != _sha256(qrels):
            raise RuntimeError("the qrels file differs from the one the hybrid bands were frozen with "
                               f"({len(Path(qrels).read_bytes().splitlines())} lines now); refusing to run")
    return h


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
