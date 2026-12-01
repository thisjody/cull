"""Run NIST's TREC 2010 learning-task toolkit (dolegal10eval + calc1.c + calc2.c) on a run.

The toolkit is used unmodified. It needs gcc and dos2unix; when dos2unix is
missing, a shim (strip trailing CR) is put first on PATH. It writes scratch
files to /tmp (/tmp/calc1, /tmp/calc2, /tmp/pre, /tmp/joined), as published.

Run format (2010 learning-task guidelines, section 3):
    requestid Q0 docid rank estP runid
The toolkit joins run lines to the qrels on TOPIC:DOCID, so both must be sorted
in the same collation; LC_ALL=C is set (the published qrels are C-sorted).

Its estimate of relevant documents in the top i is, per stratum, the judged
relevant fraction among the stratum's documents in the top i times the number of
the stratum's documents in the top i. Recall@i divides that by the same quantity
at the bottom of the ranking.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np

from cull.estimator import rank_order

TOOLKIT_FILES = ("dolegal10eval", "calc1.c", "calc2.c")


def write_run(path: str | Path, runs: dict[int, tuple[np.ndarray, np.ndarray]], runid: str) -> None:
    """Write a learning-task run. runs = {topic: (docids, scores)} covering the whole collection.

    Ranks follow the estimator's order (score descending, docid ascending). estP is
    the score min-max scaled to [0, 1]; the toolkit uses estP only for its own
    estimated-recall columns, never for the recall this project compares.
    """
    with open(path, "w") as f:
        for topic in sorted(runs):
            docids, scores = runs[topic]
            scores = np.asarray(scores, dtype=np.float64)
            o = rank_order(scores, docids)
            lo, hi = float(scores.min()), float(scores.max())
            span = hi - lo if hi > lo else 1.0
            for rank, i in enumerate(o, start=1):
                p = (scores[i] - lo) / span
                f.write(f"{topic} Q0 {docids[i]} {rank} {p:.6f} {runid}\n")


def run_toolkit(toolkit_dir: str | Path, qrels: str | Path, run: str | Path, workdir: str | Path) -> Path:
    """Run dolegal10eval in `workdir`. Returns the path of the .table file."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    for f in TOOLKIT_FILES:
        shutil.copy(Path(toolkit_dir) / f, workdir / f)
    run_local = workdir / Path(run).name
    if Path(run).resolve() != run_local.resolve():
        shutil.copy(run, run_local)
    env = dict(os.environ, LC_ALL="C")
    if shutil.which("dos2unix") is None:
        shim = workdir / "shim"
        shim.mkdir(exist_ok=True)
        (shim / "dos2unix").write_text("#!/bin/sh\nexec sed 's/\\r$//'\n")
        (shim / "dos2unix").chmod(0o755)
        env["PATH"] = f"{shim}:{env['PATH']}"
    subprocess.run(
        ["bash", "dolegal10eval", str(Path(qrels).resolve()), run_local.name],
        cwd=workdir,
        env=env,
        check=True,
    )
    return workdir / (run_local.name + ".table")


_TOPIC = re.compile(r"^==== Topic (\d+) ====")


def parse_table(path: str | Path, k: int = 20_000) -> dict[int, dict[str, float]]:
    """Read recall@k (and the collection size n) per topic from a toolkit .table file."""
    out: dict[int, dict[str, float]] = {}
    topic = None
    last: dict[int, list[str]] = {}
    for line in Path(path).read_text().splitlines():
        m = _TOPIC.match(line)
        if m:
            topic = int(m.group(1))
            continue
        if topic is None:
            continue
        tok = line.split()
        if len(tok) == 10 and tok[0].isdigit():
            i = int(tok[0])
            last[topic] = tok
            if i == k:
                out.setdefault(topic, {})["recall"] = float(tok[3].strip("()"))
                out[topic]["relevant_in_top_k"] = float(tok[2])
    for t, tok in last.items():
        out.setdefault(t, {})["n"] = int(tok[0])
        out[t]["r_total"] = float(tok[2])
    return out
