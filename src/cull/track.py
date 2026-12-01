"""MLflow tracking, file-backed. Every scoring run logs parameters, the code sha,
the sha256 of every input data file, recall@k per topic with its interval, wall
time and an estimated compute cost. Never logs document text or ids.

Tracking store: $MLFLOW_TRACKING_URI, else a SQLite file at ~/scratch/cull/mlruns/mlflow.db
with artifacts under ~/scratch/cull/mlruns/artifacts. Still file-backed, one file;
MLflow 3 refuses the plain ./mlruns directory store ("maintenance mode") and
names SQLite as the replacement.
Code sha: $CULL_GIT_SHA (the box gets a tarball, not a clone), else `git rev-parse`.
Cost: wall hours x $CULL_VM_USD_PER_HOUR (default 0.38, GCP on-demand n1-standard-8
in us-central1, the box this runs on). Disk and network are not counted.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

VM_USD_PER_HOUR = float(os.environ.get("CULL_VM_USD_PER_HOUR", "0.38"))
EXPERIMENT = "cull-recall-at-20k"


def git_sha() -> str:
    env = os.environ.get("CULL_GIT_SHA")
    if env:
        return env
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return "unknown"


def sha256_file(path: str | Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(chunk):
            h.update(b)
    return h.hexdigest()


MLRUNS = Path.home() / "scratch" / "cull" / "mlruns"


def tracking_uri() -> str:
    env = os.environ.get("MLFLOW_TRACKING_URI")
    if env:
        return env
    MLRUNS.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{MLRUNS / 'mlflow.db'}"


class _Logger:
    """Callable logger for one run: log(estimates, prefix=""), log.metrics({...})."""

    def __init__(self, mlflow):
        self._m = mlflow

    def __call__(self, estimates, prefix: str = "") -> None:
        for e in estimates:
            t = e.topic
            self._m.log_metric(f"{prefix}recall_at_20k.{t}", e.recall)
            self._m.log_metric(f"{prefix}recall_at_20k.{t}.lo95", e.lo)
            self._m.log_metric(f"{prefix}recall_at_20k.{t}.hi95", e.hi)
            self._m.log_metric(f"{prefix}r_hat.{t}", e.r_hat)
            self._m.log_metric(f"{prefix}n_scored.{t}", e.n_scored)

    def metrics(self, values: dict[str, float]) -> None:
        for k, v in values.items():
            self._m.log_metric(k, float(v))


@contextmanager
def scoring_run(name: str, params: dict, inputs: dict[str, str | Path]):
    """Context manager yielding a logger (see _Logger).

    `inputs` maps a label to a data file; each file's sha256 is logged as a tag.
    The bootstrap settings every interval uses are logged on every run. Wall time
    and cost are logged even if the body raises.
    """
    import mlflow

    from cull.estimator import LEVEL_DEFAULT, REPS_DEFAULT, SEED_DEFAULT

    mlflow.set_tracking_uri(tracking_uri())
    if mlflow.get_experiment_by_name(EXPERIMENT) is None:
        mlflow.create_experiment(EXPERIMENT, artifact_location=(MLRUNS / "artifacts").as_uri())
    mlflow.set_experiment(EXPERIMENT)
    t0 = time.time()
    with mlflow.start_run(run_name=name):
        mlflow.set_tag("git_sha", git_sha())
        for label, path in inputs.items():
            mlflow.set_tag(f"sha256.{label}", sha256_file(path))
        boot = {"bootstrap_reps": REPS_DEFAULT, "bootstrap_seed": SEED_DEFAULT, "interval_level": LEVEL_DEFAULT}
        mlflow.log_params({k: str(v) for k, v in {**boot, **params}.items()})
        try:
            yield _Logger(mlflow)
        finally:
            wall = time.time() - t0
            mlflow.log_metric("wall_seconds", wall)
            mlflow.log_metric("compute_usd_est", wall / 3600 * VM_USD_PER_HOUR)
