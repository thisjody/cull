"""`cull claude-run` (tune / heldout / test) and the hybrid freeze, end to end on synthetic
data with a fake CLI: no model, no network, no real data."""

from __future__ import annotations

import json

import pandas as pd
import pytest

pytest.importorskip("judge_kit")
pytest.importorskip("mlflow")

from cull import cli  # noqa: E402
from cull import data as D  # noqa: E402
from cull.contenders import claude_judge as J  # noqa: E402

from test_claude_judge import fake_reply  # noqa: E402


@pytest.fixture
def world(tmp_path, monkeypatch):
    from cull import track

    raw = tmp_path / "raw"
    raw.mkdir()
    rows, qrows = [], []
    for t in D.TOPICS:
        for i in range(40):
            d = f"3.{t}.{i}"
            rows.append(f"{d},{t},{int(i % 3 == 0)},{d}\n")
        for i in range(40, 60):  # judged, non-seed: the test sample
            qrows.append(f"{t}:3.{t}.{i} 100 {int(i % 4 == 0)}\n")
    (raw / "seed.csv").write_text("".join(rows))
    (raw / "qrels.t10legallearn").write_text("".join(qrows))
    pd.DataFrame({"docid": ["x"], "text": [""]}).to_parquet(tmp_path / "corpus.parquet")
    monkeypatch.setenv("CULL_DATA", str(tmp_path))
    monkeypatch.setenv("MLFLOW_TRACKING_URI", f"sqlite:///{tmp_path / 'm.db'}")
    monkeypatch.setattr(track, "MLRUNS", tmp_path)
    monkeypatch.setattr(cli, "_claude_texts", lambda ids: ({i: f"text of {i}" for i in ids}, "rev"))
    monkeypatch.setattr(cli, "_claude_cli_version", lambda: "test")
    calls = []

    def runner(argv, stdin, cwd):
        calls.append(stdin)
        n = int(stdin.rsplit(".", 1)[1])
        return fake_reply(result=json.dumps({"likelihood": 80 if n % 3 == 0 else 20, "reason": "r"}))

    monkeypatch.setattr(J, "subprocess_runner", runner)
    return tmp_path, calls


def test_tune_round_records_judge_kit_rounds_only_from_round_one(world, monkeypatch):
    tmp, calls = world
    cli.main(["claude-run", "--phase", "tune", "--round", "0", "--workers", "2"])
    out = json.loads((tmp / "results" / "claude_tune_r0.json").read_text())
    assert out["agreement"]["all"]["agreement"]["rate"] == 1.0  # the fake answers by the label pattern
    assert out["new_calls"] == len(calls) > 0
    from judge_kit import Vault

    assert Vault(tmp / "judge" / "vault-206").current().tune_rounds == 0
    monkeypatch.setitem(J.SHARES_WORDS, 1, "A loosened sentence.")
    cli.main(["claude-run", "--phase", "tune", "--round", "1", "--workers", "2"])
    n = len(calls)
    cli.main(["claude-run", "--phase", "tune", "--round", "1", "--workers", "2"])  # resume: no new calls, no second record
    assert len(calls) == n
    assert Vault(tmp / "judge" / "vault-206").current().tune_rounds == 1


def test_test_phase_refused_before_the_heldout_open_then_pauses_at_the_usage_check(world, monkeypatch):
    tmp, calls = world
    with pytest.raises(SystemExit):
        cli.main(["claude-run", "--phase", "test", "--round", "0"])
    with pytest.raises(SystemExit):  # no tuning round scored yet: no pre-registered pick to freeze
        cli.main(["claude-run", "--phase", "heldout", "--round", "0"])
    cli.main(["claude-run", "--phase", "tune", "--round", "0", "--workers", "2"])
    monkeypatch.setitem(J.SHARES_WORDS, 1, "A loosened sentence.")
    with pytest.raises(SystemExit):  # round 1 was never scored, round 0 is the pick
        cli.main(["claude-run", "--phase", "heldout", "--round", "1"])
    cli.main(["claude-run", "--phase", "heldout", "--round", "0", "--workers", "2"])
    out = json.loads((tmp / "results" / "claude_heldout_r0.json").read_text())
    assert out["agreement"]["all"]["missing"] == 0 and out["agreement"]["all"]["auc"] == 1.0
    with pytest.raises(SystemExit):  # the set is spent: no second open, not even for another prompt
        cli.main(["claude-run", "--phase", "heldout", "--round", "1"])
    cli.main(["claude-run", "--phase", "heldout", "--round", "0"])  # same config: rescored from the kept labels, no calls
    with pytest.raises(SystemExit):  # hybrid bands not frozen yet
        cli.main(["claude-run", "--phase", "test", "--round", "0"])
    cli.main(["hybrid-freeze"])
    monkeypatch.setattr(cli, "TEST_USAGE_CHECK_CALLS", 10)
    before = len(calls)
    with pytest.raises(SystemExit) as e:
        cli.main(["claude-run", "--phase", "test", "--round", "0", "--workers", "2"])
    test_run = __import__("mlflow").search_runs(experiment_names=["cull-recall-at-20k"], filter_string="tags.mlflow.runName = 'claude-test-r0'", output_format="list")[0]
    assert "sha256.qrels" in test_run.data.tags and "sha256.hybrid_bands" in test_run.data.tags
    assert e.value.code == 3 and len(calls) - before == 10
    with pytest.raises(SystemExit) as e:  # still paused without the flag
        cli.main(["claude-run", "--phase", "test", "--round", "0"])
    assert e.value.code == 3 and len(calls) - before == 10
    cli.main(["claude-run", "--phase", "test", "--round", "0", "--past-usage-check", "--workers", "2"])
    assert len(calls) - before == 60  # 20 per request, no repeats
    (tmp / "judge" / "hybrid_bands.json").unlink()
    with pytest.raises(SystemExit):  # bands can't be frozen once test judgments exist
        cli.main(["hybrid-freeze"])


def test_claude_scores_from_the_test_judgments(world, monkeypatch):
    tmp, calls = world
    cli.main(["claude-run", "--phase", "tune", "--round", "0", "--workers", "2"])
    cli.main(["claude-run", "--phase", "heldout", "--round", "0", "--workers", "2"])
    cli.main(["hybrid-freeze"])
    with pytest.raises(SystemExit):  # no test judgments yet
        cli.main(["claude-scores"])
    cli.main(["claude-run", "--phase", "test", "--round", "0", "--past-usage-check", "--workers", "2"])
    cli.main(["claude-scores"])
    sc = pd.read_parquet(tmp / "scores" / "claude.parquet")
    assert len(sc) == 60 and set(sc["score"]) <= {20.0, 80.0}
    res = json.loads((tmp / "results" / "claude.json").read_text())
    assert set(res["topics"]) == {"206", "201", "202"}
    assert res["calls"] == 60 and res["prompt_tokens_mean"] > 0


def test_test_phase_refused_with_bands_frozen_but_the_heldout_set_unopened(world, monkeypatch):
    """The held-out guard on its own: the bands are frozen, so only the vault check can refuse."""
    tmp, calls = world
    cli.main(["claude-run", "--phase", "tune", "--round", "0", "--workers", "2"])
    cli.main(["hybrid-freeze"])
    before = len(calls)
    with pytest.raises(SystemExit, match="opens only after the held-out set was opened"):
        cli.main(["claude-run", "--phase", "test", "--round", "0", "--past-usage-check", "--workers", "2"])
    assert len(calls) == before  # no test document was sent
