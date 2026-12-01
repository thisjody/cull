"""Synthetic judgments shaped like the track's (no real data)."""

from __future__ import annotations

import numpy as np
import pandas as pd

STRATA_SHAPE = ((100, 300, 1.0, 0.5), (1000, 3000, 0.1, 0.15), (10000, 20000, 0.01, 0.03), (1000000, 200000, 0.002, 0.002))


def make_qrels(topic: int = 206, seed: int = 0, shape=STRATA_SHAPE) -> pd.DataFrame:
    """One topic: per stratum (size, judged fraction, relevance rate)."""
    rng = np.random.default_rng(seed)
    rows = []
    n = 0
    for stratum, size, frac, prel in shape:
        judged = rng.random(size) < frac
        rel = rng.random(size) < prel
        labels = np.where(judged, rel.astype(int), -1)
        ids = [f"3.{n + i}.SYN" for i in range(size)]
        n += size
        rows.append(pd.DataFrame({"topic": topic, "docid": ids, "stratum": stratum, "label": labels}))
    return pd.concat(rows, ignore_index=True)
