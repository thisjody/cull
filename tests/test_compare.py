"""`cull compare` on a tiny synthetic data directory: what the MLflow run and
compare.json record (no real data)."""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from cull import data as D
from synth import make_qrels

mlflow = pytest.importorskip("mlflow")

SHAPE = ((100, 40, 1.0, 0.5), (1000, 150, 0.3, 0.1), (10000, 300, 0.2, 0.03), (1000000, 1500, 0.1, 0.01))


def _world(tmp_path, seeds_scored: int, extra=()):
    raw = tmp_path / "raw"
    raw.mkdir()
    q = pd.concat([make_qrels(topic=t, seed=i, shape=SHAPE) for i, t in enumerate(D.TOPICS)])
    with open(raw / "qrels.t10legallearn", "w") as f:
        for r in q.itertuples():
            f.write(f"{r.topic}:{r.docid} {r.stratum} {r.label}\n")
    (raw / "seed.csv").write_text("".join(f"x{t},{t},1,x{t}\n" for t in D.TOPICS))
    judged = q[q["label"] >= 0]
    sc = tmp_path / "scores"
    sc.mkdir()
    rng = np.random.default_rng(0)
    names = ["bm25", "linear", "dense"] + [f"crossenc-seed{i}" for i in range(seeds_scored)] + list(extra)
    for n in names:
        pd.DataFrame({"topic": judged["topic"], "docid": judged["docid"], "score": rng.random(len(judged)) + judged["label"]}).to_parquet(sc / f"{n}.parquet", index=False)
    return names


def _run(tmp_path, monkeypatch, seeds_scored, extra=()):
    from cull import cli, track

    names = _world(tmp_path, seeds_scored, extra)
    monkeypatch.setenv("CULL_DATA", str(tmp_path))
    monkeypatch.setenv("MLFLOW_TRACKING_URI", f"sqlite:///{tmp_path / 'm.db'}")
    monkeypatch.setattr(track, "MLRUNS", tmp_path)
    cli.main(["compare"])
    run = mlflow.search_runs(experiment_names=[track.EXPERIMENT], output_format="list")[0]
    return names, run, json.loads((tmp_path / "results" / "compare.json").read_text())


def test_compare_hashes_every_score_file_it_reads(tmp_path, monkeypatch):
    names, run, _ = _run(tmp_path, monkeypatch, 5)
    for n in names:
        assert f"sha256.scores.{n}" in run.data.tags


def test_h1_needs_all_five_seeds(tmp_path, monkeypatch):
    _, _, out = _run(tmp_path, monkeypatch, 2)
    assert "H1" not in out["verdicts"]
    assert out["verdicts"]["H1_not_read"]["seeds_scored"] == 2


def test_h1_read_with_five_seeds(tmp_path, monkeypatch):
    _, _, out = _run(tmp_path, monkeypatch, 5)
    assert out["verdicts"]["H1"]["seeds"] == 5


def test_claude_and_hybrid_rows_are_compared_and_h2_h3_read(tmp_path, monkeypatch):
    _, run, out = _run(tmp_path, monkeypatch, 5, extra=("claude", "hybrid-5pct", "hybrid-10pct"))
    for key in ("claude - linear", "claude - bm25", "claude - crossenc-mean", "hybrid-5pct - claude", "hybrid-10pct - claude", "hybrid-5pct - linear"):
        assert key in out["paired"], key
    assert "claude" in out["what_if"] and "hybrid-5pct" in out["what_if"]
    h2 = out["verdicts"]["H2"]
    assert set(h2["claude_minus_linear"]) == {"206", "201", "202"} or set(h2["claude_minus_linear"]) == {206, 201, 202}
    assert isinstance(h2["holds"], bool)
    h3 = out["verdicts"]["H3"]
    assert set(h3) >= {"hybrid-5pct", "hybrid-10pct"}
    assert h3["hybrid-5pct"]["cost_share_of_claude_alone"] == pytest.approx(34_280 / 685_592)
    for k in ("hybrid-5pct", "hybrid-10pct"):
        assert isinstance(h3[k]["holds"], bool)
