"""MLflow logging: every scoring run records the bootstrap settings, every input's
sha256, and any extra estimate sets or metrics (e.g. the NIST cross-check)."""

from __future__ import annotations

import pytest

from cull import estimator as E

mlflow = pytest.importorskip("mlflow")


def test_run_logs_bootstrap_params_inputs_and_extras(tmp_path, monkeypatch):
    from cull import track

    monkeypatch.setenv("MLFLOW_TRACKING_URI", f"sqlite:///{tmp_path / 'm.db'}")
    monkeypatch.setattr(track, "MLRUNS", tmp_path)
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("x")
    b.write_text("y")
    est = E.Estimate(topic=206, k=20000, recall=0.5, lo=0.4, hi=0.6, r_hat=866.0, n_scored=2701, reps=2000, seed=0)
    with track.scoring_run("t", {"contender": "t"}, {"a": a, "b": b}) as log:
        log([est])
        log([est], prefix="all_judged.")
        log.metrics({"nist.recall_at_20k.206": 0.617})
    run = mlflow.search_runs(experiment_names=[track.EXPERIMENT], output_format="list")[0]
    p, m, t = run.data.params, run.data.metrics, run.data.tags
    assert p["bootstrap_reps"] == str(E.REPS_DEFAULT)
    assert p["bootstrap_seed"] == "0"
    assert p["interval_level"] == "0.95"
    assert t["sha256.a"] == track.sha256_file(a)
    assert t["sha256.b"] == track.sha256_file(b)
    assert m["recall_at_20k.206"] == 0.5
    assert m["all_judged.recall_at_20k.206.lo95"] == 0.4
    assert m["nist.recall_at_20k.206"] == 0.617
    assert "wall_seconds" in m and "compute_usd_est" in m
