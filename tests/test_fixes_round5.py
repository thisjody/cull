"""Tests for the fifth review round (blind whole-tree review of d4cb9ac). Each was shown
failing against the code before its fix (verification/results/fixes.md, round 5).
No network, no real data, no model."""

from __future__ import annotations

import json
import stat

import pytest
from test_fixes_round3 import _through_heldout
from test_fixes_round4 import LIMIT_REPLY, _vault_state


def _records(path):
    return [json.loads(ln) for ln in path.read_text().splitlines() if ln.strip()]


def _strip_hash(path):
    recs = _records(path)
    for r in recs:
        r.pop("config_hash", None)
    path.write_text("".join(json.dumps(r) + "\n" for r in recs))


def _tune_events(tmp, t=206):
    from judge_kit import Vault

    return [e for e in Vault(tmp / "judge" / f"vault-{t}").events() if e.get("event") == "tune"]


# ---------------------------------------------------------------- 1: judgments carry the config hash


def test_tune_rerun_after_a_config_edit_judges_again(cworld, monkeypatch):
    """Round 0 judged, then its config edited (effort): a rerun must judge every item again
    under the new config, not restamp the old judgments with the new hash."""
    from cull import cli
    from cull.contenders import claude_judge as J

    tmp, state = cworld
    cli.main(["claude-run", "--phase", "tune", "--round", "0", "--workers", "2"])
    first = json.loads((tmp / "results" / "claude_tune_r0.json").read_text())
    monkeypatch.setattr(J, "EFFORT", "medium")
    before = len(state["calls"])
    cli.main(["claude-run", "--phase", "tune", "--round", "0", "--workers", "2"])
    out = json.loads((tmp / "results" / "claude_tune_r0.json").read_text())
    assert out["config_hash"] != first["config_hash"]
    assert len(state["calls"]) - before == out["items"] == out["new_calls"]


def test_judgment_records_carry_the_config_hash(cworld):
    from cull import cli

    tmp, state = cworld
    cli.main(["claude-run", "--phase", "tune", "--round", "0", "--workers", "2"])
    ch = json.loads((tmp / "results" / "claude_tune_r0.json").read_text())["config_hash"]
    recs = _records(tmp / "judge" / "tune_r0.jsonl")
    assert recs and all(r.get("config_hash") == ch for r in recs)


def test_tune_records_without_a_hash_are_judged_again(cworld):
    """Records from before the hash was written can't show which config judged them: for a
    tuning round they count as not judged."""
    from cull import cli

    tmp, state = cworld
    cli.main(["claude-run", "--phase", "tune", "--round", "0", "--workers", "2"])
    _strip_hash(tmp / "judge" / "tune_r0.jsonl")
    before = len(state["calls"])
    cli.main(["claude-run", "--phase", "tune", "--round", "0", "--workers", "2"])
    out = json.loads((tmp / "results" / "claude_tune_r0.json").read_text())
    assert len(state["calls"]) - before == out["items"]


def test_tune_rerun_with_the_same_config_still_resumes(cworld):
    """Guard: an unchanged config makes no new calls."""
    from cull import cli

    tmp, state = cworld
    cli.main(["claude-run", "--phase", "tune", "--round", "0", "--workers", "2"])
    before = len(state["calls"])
    cli.main(["claude-run", "--phase", "tune", "--round", "0", "--workers", "2"])
    assert len(state["calls"]) == before


def test_heldout_and_test_judgments_without_a_hash_still_load(cworld):
    """Guard: the recorded held-out and test judgments predate the hash. They still count as
    judged (the vault ties those phases to one config), and claude-scores still scores them."""
    from cull import cli

    tmp, state = cworld
    _through_heldout(cli)
    cli.main(["hybrid-freeze"])
    cli.main(["claude-run", "--phase", "test", "--round", "0", "--workers", "2"])
    _strip_hash(tmp / "judge" / "heldout_r0.jsonl")
    _strip_hash(tmp / "judge" / "test.jsonl")
    before = len(state["calls"])
    cli.main(["claude-run", "--phase", "heldout", "--round", "0", "--workers", "2"])
    cli.main(["claude-run", "--phase", "test", "--round", "0", "--workers", "2"])
    assert len(state["calls"]) == before
    cli.main(["claude-scores"])
    assert json.loads((tmp / "results" / "claude.json").read_text())["calls"] == 60


def test_load_judgments_filters_by_config_hash(tmp_path):
    from cull.contenders import claude_judge as J

    p = tmp_path / "j.jsonl"
    p.write_text("".join(json.dumps(r) + "\n" for r in [
        {"key": "a", "likelihood": 10.0, "config_hash": "new"},
        {"key": "b", "likelihood": 20.0, "config_hash": "old"},
        {"key": "c", "likelihood": 30.0},
        {"key": "a", "likelihood": 40.0, "config_hash": "old"},  # later, but another config
    ]))
    assert set(J.load_judgments(p)) == {"a", "b", "c"}  # no filter: as before
    got = J.load_judgments(p, config_hash="new", accept_unhashed=False)
    assert set(got) == {"a"} and got["a"].likelihood == 10.0
    assert set(J.load_judgments(p, config_hash="new")) == {"a", "c"}


# ---------------------------------------------------------------- 2: held-out exit codes


def test_heldout_stopped_by_a_limit_exits_4(cworld, monkeypatch):
    from cull import cli
    from cull.contenders import claude_judge as J

    tmp, state = cworld
    cli.main(["claude-run", "--phase", "tune", "--round", "0", "--workers", "2"])
    monkeypatch.setattr(J, "subprocess_runner", lambda argv, stdin, cwd: LIMIT_REPLY)
    with pytest.raises(SystemExit) as e:
        cli.main(["claude-run", "--phase", "heldout", "--round", "0", "--workers", "1"])
    assert e.value.code == 4
    assert _vault_state(tmp) == "frozen"  # judged nothing, opened nothing


def test_heldout_with_items_left_without_judgment_exits_5(cworld):
    from cull import cli

    tmp, state = cworld
    cli.main(["claude-run", "--phase", "tune", "--round", "0", "--workers", "2"])
    state["bad"] = {f"201:3.201.{i}" for i in range(40)}  # every 201 seed id fails, twice
    with pytest.raises(SystemExit) as e:
        cli.main(["claude-run", "--phase", "heldout", "--round", "0", "--workers", "2"])
    assert e.value.code == 5
    assert _vault_state(tmp, 201) == "frozen"


# ---------------------------------------------------------------- 3: a nonzero exit with text on stdout


def _fake_cli(tmp_path, monkeypatch, body):
    fake = tmp_path / "claude"
    fake.write_text("#!/usr/bin/env bash\ncat >/dev/null\n" + body)
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("CULL_CLAUDE_BIN", str(fake))


def test_login_failure_on_stdout_is_classified_as_auth(tmp_path, monkeypatch):
    from cull.contenders import claude_judge as J

    _fake_cli(tmp_path, monkeypatch, "echo 'Invalid API key · Please run /login'\nexit 1\n")
    with pytest.raises(J.RunnerError) as e:
        J.subprocess_runner(["claude", "-p"], "doc", str(tmp_path))
    assert e.value.kind == "exit_1:auth"
    assert J.judge_one("SYS", "doc").error == "runner:exit_1:auth"


def test_other_text_on_stdout_with_a_nonzero_exit_is_a_runner_error(tmp_path, monkeypatch):
    from cull.contenders import claude_judge as J

    _fake_cli(tmp_path, monkeypatch, "echo 'something broke'\necho 'Not logged in' >&2\nexit 2\n")
    with pytest.raises(J.RunnerError) as e:
        J.subprocess_runner(["claude", "-p"], "doc", str(tmp_path))
    assert e.value.kind == "exit_2:auth"  # stdout and stderr are both read


def test_a_json_reply_with_a_nonzero_exit_is_still_parsed(tmp_path, monkeypatch):
    """Guard: the CLI's own JSON error reply (exit 1) still reaches parse_reply."""
    from cull.contenders import claude_judge as J

    reply = json.dumps({"type": "result", "subtype": "error", "is_error": True, "api_error_status": 429,
                        "result": "API Error: Rate limit reached", "usage": {}})
    _fake_cli(tmp_path, monkeypatch, f"cat <<'EOF'\n{reply}\nEOF\nexit 1\n")
    assert J.judge_one("SYS", "doc").error == "cli_error:rate_limit"


# ---------------------------------------------------------------- 4: the ledger never lists a round the gate can't see


def test_a_tune_round_killed_after_the_ledger_record_blocks_the_heldout_check(cworld, monkeypatch):
    """Round 1 is recorded in the ledger, then the run dies before a judgment lands: the held-out
    gate must refuse, not pick over round 0 alone."""
    from cull import cli
    from cull.contenders import claude_judge as J

    tmp, state = cworld
    cli.main(["claude-run", "--phase", "tune", "--round", "0", "--workers", "2"])
    real = J.judge_many

    def killed(*a, **k):
        raise RuntimeError("killed")

    monkeypatch.setattr(J, "judge_many", killed)
    with pytest.raises(RuntimeError):
        cli.main(["claude-run", "--phase", "tune", "--round", "1", "--workers", "2"])
    monkeypatch.setattr(J, "judge_many", real)
    assert _tune_events(tmp)  # the round is in the ledger
    with pytest.raises(SystemExit) as e:
        cli.main(["claude-run", "--phase", "heldout", "--round", "0", "--workers", "2"])
    assert "round 1" in str(e.value.code)
    assert _vault_state(tmp) == "sealed"


def test_a_tune_round_killed_loading_texts_is_not_in_the_ledger_unseen(cworld, monkeypatch):
    """The run dies loading the texts: either the ledger does not list round 1, or the gate
    can see the round was started."""
    from cull import cli

    tmp, state = cworld
    cli.main(["claude-run", "--phase", "tune", "--round", "0", "--workers", "2"])

    def dies(ids):
        raise RuntimeError("tokenizer download failed")

    monkeypatch.setattr(cli, "_claude_texts", dies)
    with pytest.raises(RuntimeError):
        cli.main(["claude-run", "--phase", "tune", "--round", "1", "--workers", "2"])
    assert not _tune_events(tmp) or (tmp / "judge" / "tune_r1.jsonl").exists()


def test_a_completed_tune_round_is_still_in_the_ledger(cworld):
    """Guard: moving the record does not drop it."""
    from cull import cli

    tmp, state = cworld
    cli.main(["claude-run", "--phase", "tune", "--round", "1", "--workers", "2"])
    assert len(_tune_events(tmp)) == 1
