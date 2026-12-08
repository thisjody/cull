"""Hypothesis profiles. `pytest --hypothesis-profile=gate` is the counted gate run
(VERIFICATION.md): 2,000 examples for each property that leaves max_examples to the profile."""

import json

import pytest
from hypothesis import settings

settings.register_profile("gate", max_examples=2000)


@pytest.fixture
def cworld(tmp_path, monkeypatch):
    """A tiny seed, qrels and corpus, a fake Claude CLI that answers from the document id, and MLflow
    in tmp: enough to drive `claude-run` through every phase. Returns (tmp_path, state)."""
    pytest.importorskip("judge_kit")
    pytest.importorskip("mlflow")
    import pandas as pd
    from test_claude_judge import fake_reply

    from cull import cli, track
    from cull import data as D
    from cull.contenders import claude_judge as J

    raw = tmp_path / "raw"
    raw.mkdir()
    rows, qrows = [], []
    for t in D.TOPICS:
        for i in range(40):
            d = f"3.{t}.{i}"
            rows.append(f"{d},{t},{int(i % 3 == 0)},{d}\n")
        for i in range(40, 60):
            qrows.append(f"{t}:3.{t}.{i} 100 {int(i % 4 == 0)}\n")
    (raw / "seed.csv").write_text("".join(rows))
    (raw / "qrels.t10legallearn").write_text("".join(qrows))
    pd.DataFrame({"docid": ["x"], "text": [""]}).to_parquet(tmp_path / "corpus.parquet")
    monkeypatch.setenv("CULL_DATA", str(tmp_path))
    monkeypatch.setenv("MLFLOW_TRACKING_URI", f"sqlite:///{tmp_path / 'm.db'}")
    monkeypatch.setattr(track, "MLRUNS", tmp_path)
    monkeypatch.setattr(cli, "_claude_texts", lambda ids: ({i: f"text of {i}" for i in ids}, "rev"))
    monkeypatch.setattr(cli, "_claude_cli_version", lambda: "test")
    state = {"calls": [], "bad": set(), "bad_first": 0}

    def runner(argv, stdin, cwd):
        state["calls"].append(stdin)
        if len(state["calls"]) <= state["bad_first"] or stdin.rsplit(" ", 1)[-1] in state["bad"]:
            return fake_reply(result="no json here")
        n = int(stdin.rsplit(".", 1)[1])
        return fake_reply(result=json.dumps({"likelihood": 80 if n % 3 == 0 else 20, "reason": "r"}))

    monkeypatch.setattr(J, "subprocess_runner", runner)
    return tmp_path, state
