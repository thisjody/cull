"""Run NIST's TREC 2010 learning-task toolkit (dolegal10eval + calc1.c + calc2.c) on a run.

The three files must match the digests pinned in scripts/SHA256SUMS.expected,
checked here before anything runs (refused if they differ or that file is
missing). The published script writes scratch files to fixed /tmp paths
(/tmp/calc1, /tmp/calc2, /tmp/pre, /tmp/joined, /tmp/summary), which another
local user could plant; the copy run here has every "/tmp/" replaced by a
private (0700) scratch directory inside the work directory, removed afterwards.
The download in raw/ is never edited. The toolkit gets a minimal environment
(PATH, HOME, LC_ALL=C, TMPDIR), not the caller's. It needs gcc and dos2unix;
when dos2unix is missing, a shim (strip trailing CR) is put first on PATH.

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

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from cull.estimator import rank_order

TOOLKIT_FILES = ("dolegal10eval", "calc1.c", "calc2.c")
# The digests fetch.sh checks: <repo>/scripts/SHA256SUMS.expected (this file is <repo>/src/cull/nist.py).
EXPECTED_SUMS = Path(__file__).resolve().parents[2] / "scripts" / "SHA256SUMS.expected"


class ToolkitRefused(RuntimeError):
    """NIST's toolkit was not run: its files don't match the pinned digests, or can't be checked."""


def verified_toolkit(toolkit_dir: str | Path) -> dict[str, bytes]:
    """Each toolkit file's bytes, read once, checked against EXPECTED_SUMS. Raises ToolkitRefused."""
    expected = Path(EXPECTED_SUMS)
    if not expected.is_file():
        raise ToolkitRefused(f"refusing to run NIST's toolkit: the pinned digests ({expected}) were not found")
    want = {}
    for line in expected.read_text().splitlines():
        tok = line.split()
        if len(tok) == 2:
            want[tok[1]] = tok[0].lower()
    out, bad = {}, []
    for f in TOOLKIT_FILES:
        p = Path(toolkit_dir) / f
        data = p.read_bytes() if p.is_file() else None
        if f not in want or data is None or hashlib.sha256(data).hexdigest() != want[f]:
            bad.append(f)
        else:
            out[f] = data
    if bad:
        raise ToolkitRefused(
            f"refusing to run NIST's toolkit: {len(bad)} of {len(TOOLKIT_FILES)} files do not match "
            f"{expected.name}: {', '.join(bad)}"
        )
    return out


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
    files = verified_toolkit(toolkit_dir)
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="scratch-", dir=workdir))  # mode 0700
    try:
        # The script runs with cwd=workdir, so a relative path names the private directory
        # (mkdtemp's name is letters, digits, _ and -; nothing for the shell to split or expand).
        script = files["dolegal10eval"].replace(b"/tmp/", f"./{scratch.name}/".encode())
        if b"/tmp" in script:
            raise ToolkitRefused("refusing to run NIST's toolkit: /tmp is still named in the script after the rewrite")
        files = {**files, "dolegal10eval": script}
        for f in TOOLKIT_FILES:
            (workdir / f).unlink(missing_ok=True)
            (workdir / f).write_bytes(files[f])
        run_local = workdir / Path(run).name
        if Path(run).resolve() != run_local.resolve():
            shutil.copy(run, run_local)
        env = {
            "PATH": os.environ.get("PATH", os.defpath),
            "HOME": os.environ.get("HOME", str(workdir)),
            "LC_ALL": "C",
            "TMPDIR": str(scratch.resolve()),  # gcc's and sort's own temporary files
        }
        if shutil.which("dos2unix") is None:
            shim = workdir / "shim"
            shim.mkdir(exist_ok=True)
            # As dos2unix: file arguments are converted in place; with none, stdin to stdout
            # (NIST's script uses it as a filter in a pipeline).
            (shim / "dos2unix").write_text(
                "#!/bin/sh\n"
                "[ $# -eq 0 ] && exec sed 's/\\r$//'\n"
                "for f in \"$@\"; do\n"
                "  sed 's/\\r$//' \"$f\" > \"$f.dos2unix.tmp\" && mv -f \"$f.dos2unix.tmp\" \"$f\" || exit 1\n"
                "done\n"
            )
            (shim / "dos2unix").chmod(0o755)
            env["PATH"] = f"{shim}:{env['PATH']}"
        subprocess.run(
            ["bash", "dolegal10eval", str(Path(qrels).resolve()), run_local.name],
            cwd=workdir,
            env=env,
            check=True,
        )
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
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
