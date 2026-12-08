"""Tests for the fourth review round (blind whole-tree review of d46b13d). Each was shown
failing against the code before its fix (verification/results/fixes.md, round 4).
No network, no real data, no model."""

from __future__ import annotations

import gzip
import hashlib
import json
import stat
from pathlib import Path

import pytest
from test_fixes_round3 import _fetch, _fetch_env, _through_heldout

ROOT = Path(__file__).resolve().parents[1]

LIMIT_REPLY = json.dumps({"type": "result", "subtype": "error", "is_error": True, "api_error_status": 429,
                          "result": "API Error: Rate limit reached", "usage": {}})


# ---------------------------------------------------------------- 1: the usage-check pause


def _to_test_phase(cli):
    _through_heldout(cli)
    cli.main(["hybrid-freeze"])


def test_limit_abort_before_the_usage_check_exits_4_not_3(cworld, monkeypatch):
    """8 limit errors in a row stop the run long before ~1,000 calls: that is exit 4 (fix or
    wait, rerun), never exit 3 (which invites --past-usage-check)."""
    from cull import cli
    from cull.contenders import claude_judge as J

    tmp, state = cworld
    _to_test_phase(cli)
    sent = []
    monkeypatch.setattr(J, "subprocess_runner", lambda argv, stdin, cwd: (sent.append(stdin), LIMIT_REPLY)[1])
    with pytest.raises(SystemExit) as e:
        cli.main(["claude-run", "--phase", "test", "--round", "0", "--workers", "1"])
    assert 0 < len(sent) < cli.TEST_USAGE_CHECK_CALLS
    assert e.value.code == 4
    out = json.loads((tmp / "results" / "claude_test.json").read_text())
    assert out["stopped_on_limit_errors"] and not out.get("paused_at_usage_check")


def test_a_limit_stop_that_lands_on_the_budget_is_still_exit_4(cworld, monkeypatch):
    """The 8th limit error in a row is also the last call the budget allows: still exit 4, not 3."""
    from cull import cli
    from cull.contenders import claude_judge as J

    tmp, state = cworld
    _to_test_phase(cli)
    monkeypatch.setattr(cli, "TEST_USAGE_CHECK_CALLS", 8)
    sent = []
    monkeypatch.setattr(J, "subprocess_runner", lambda argv, stdin, cwd: (sent.append(stdin), LIMIT_REPLY)[1])
    with pytest.raises(SystemExit) as e:
        cli.main(["claude-run", "--phase", "test", "--round", "0", "--workers", "1"])
    assert len(sent) == 8
    assert e.value.code == 4
    assert not json.loads((tmp / "results" / "claude_test.json").read_text()).get("paused_at_usage_check")


def test_errors_left_under_the_usage_check_exit_5_not_3(cworld):
    """A run that judged every item it was allowed (well under the check) but left errors is exit 5."""
    from cull import cli

    tmp, state = cworld
    _to_test_phase(cli)
    state["bad"] = {f"201:3.201.{i}" for i in range(40, 60)}  # every scored 201 id fails
    with pytest.raises(SystemExit) as e:
        cli.main(["claude-run", "--phase", "test", "--round", "0", "--workers", "2"])
    out = json.loads((tmp / "results" / "claude_test.json").read_text())
    assert out["items_without_judgment"] > 0 and out["new_calls"] < cli.TEST_USAGE_CHECK_CALLS
    assert e.value.code == 5
    assert not out.get("paused_at_usage_check")


def test_reaching_the_usage_check_still_pauses_with_exit_3(cworld, monkeypatch):
    """Guard: the pause itself still happens when the budget is used."""
    from cull import cli

    tmp, state = cworld
    _to_test_phase(cli)
    monkeypatch.setattr(cli, "TEST_USAGE_CHECK_CALLS", 7)
    before = len(state["calls"])
    with pytest.raises(SystemExit) as e:
        cli.main(["claude-run", "--phase", "test", "--round", "0", "--workers", "2"])
    assert e.value.code == 3 and len(state["calls"]) - before == 7
    assert json.loads((tmp / "results" / "claude_test.json").read_text())["paused_at_usage_check"]


# ---------------------------------------------------------------- 2: the held-out gate sees every round


def _vault_state(tmp, t=206):
    from judge_kit import Vault

    return Vault(tmp / "judge" / f"vault-{t}").current().state


def test_heldout_refused_while_a_round_was_killed_mid_run(cworld):
    """Round 1 was started and killed: its judgments file exists, its results file does not.
    The pick over rounds {0} must not spend the sealed set."""
    from cull import cli

    tmp, state = cworld
    cli.main(["claude-run", "--phase", "tune", "--round", "0", "--workers", "2"])
    r0 = (tmp / "judge" / "tune_r0.jsonl").read_text().splitlines(keepends=True)
    (tmp / "judge" / "tune_r1.jsonl").write_text("".join(r0[:5]))  # a few judgments landed, then the kill
    before = len(state["calls"])
    with pytest.raises(SystemExit) as e:
        cli.main(["claude-run", "--phase", "heldout", "--round", "0", "--workers", "2"])
    assert "round 1" in str(e.value.code)
    assert len(state["calls"]) == before
    assert _vault_state(tmp) == "sealed"


def test_heldout_refused_when_a_round_result_is_for_another_config(cworld):
    from cull import cli

    tmp, state = cworld
    cli.main(["claude-run", "--phase", "tune", "--round", "0", "--workers", "2"])
    f = tmp / "results" / "claude_tune_r0.json"
    rec = json.loads(f.read_text())
    rec["config_hash"] = "0" * 64
    f.write_text(json.dumps(rec))
    before = len(state["calls"])
    with pytest.raises(SystemExit) as e:
        cli.main(["claude-run", "--phase", "heldout", "--round", "0", "--workers", "2"])
    assert "config" in str(e.value.code)
    assert len(state["calls"]) == before
    assert _vault_state(tmp) == "sealed"


def test_heldout_runs_when_every_started_round_is_complete(cworld):
    """Guard: a complete round 0 and nothing else started still opens the set."""
    from cull import cli

    tmp, state = cworld
    _through_heldout(cli)
    assert _vault_state(tmp) == "spent"


# ---------------------------------------------------------------- 3: fetch.sh's decompressed judgments


def test_fetch_replaces_a_stale_decompressed_qrels(tmp_path):
    scripts, data, raw, env = _fetch_env(tmp_path)
    want = gzip.decompress((raw / "qrels.t10legallearn.gz").read_bytes())
    (raw / "qrels.t10legallearn").write_bytes(b"stale or edited\n")
    r = _fetch(scripts, data, env)
    assert r.returncode == 0, r.stderr
    assert (raw / "qrels.t10legallearn").read_bytes() == want
    line = [ln for ln in (data / "SHA256SUMS").read_text().splitlines() if ln.endswith("  qrels.t10legallearn")]
    assert line == [f"{hashlib.sha256(want).hexdigest()}  qrels.t10legallearn"]


def test_fetch_decompresses_when_the_qrels_file_is_missing(tmp_path):
    scripts, data, raw, env = _fetch_env(tmp_path)
    want = gzip.decompress((raw / "qrels.t10legallearn.gz").read_bytes())
    (raw / "qrels.t10legallearn").unlink()
    r = _fetch(scripts, data, env)
    assert r.returncode == 0, r.stderr
    assert (raw / "qrels.t10legallearn").read_bytes() == want
    assert not list(raw.glob("*.part"))


def test_fetch_never_decompresses_an_unverified_gz(tmp_path):
    """Guard: a .gz that fails its digest is never decompressed. Since round 6 the earlier
    decompressed file is removed too (raw/ keeps judgments only from a verified .gz)."""
    scripts, data, raw, env = _fetch_env(tmp_path)
    good = (raw / "qrels.t10legallearn").read_bytes()
    (raw / "qrels.t10legallearn.gz").write_bytes(gzip.compress(b"other judgments\n", mtime=0))
    r = _fetch(scripts, data, env)
    assert r.returncode != 0 and "qrels.t10legallearn.gz" in r.stdout + r.stderr
    assert not (raw / "qrels.t10legallearn").exists()
    assert not any(b"other judgments" in f.read_bytes() for f in raw.rglob("*") if f.is_file() and f.suffix != ".gz")
    assert good  # the fixture had a decompressed file before the run


# ---------------------------------------------------------------- 4: a failed login is an auth error


def _cli_error(result, status):
    return json.dumps({"type": "result", "subtype": "error", "is_error": True, "api_error_status": status,
                       "result": result, "usage": {}})


@pytest.mark.parametrize(("result", "status"), [
    ("Invalid API key · Please run /login", None),
    ("", 401),
    ("Request failed", 403),
    ("API Error: 401 Unauthorized", None),
    ("API Error: 403 Forbidden", None),
    ("Not logged in · Please run /login", None),
])
def test_login_failures_are_classified_as_auth(result, status):
    from cull.contenders import claude_judge as J

    j = J.parse_reply(_cli_error(result, status))
    assert j.error == "cli_error:auth", (result, status, j.error)


def test_a_rate_limit_is_still_a_rate_limit():
    from cull.contenders import claude_judge as J

    assert J.parse_reply(LIMIT_REPLY).error == "cli_error:rate_limit"
    assert J.parse_reply(_cli_error("Request failed", 500)).error == "cli_error:other"


def test_login_failure_on_stderr_is_classified_as_auth(tmp_path, monkeypatch):
    """The CLI exits nonzero with nothing on stdout and the message on stderr."""
    from cull.contenders import claude_judge as J

    fake = tmp_path / "claude"
    fake.write_text("#!/usr/bin/env bash\ncat >/dev/null\necho 'Invalid API key · Please run /login' >&2\nexit 1\n")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("CULL_CLAUDE_BIN", str(fake))
    with pytest.raises(J.RunnerError) as e:
        J.subprocess_runner(["claude", "-p"], "doc", str(tmp_path))
    assert e.value.kind == "exit_1:auth"


def test_a_lapsed_login_stops_the_queue(tmp_path):
    from cull.contenders import claude_judge as J

    sent = []

    def runner(argv, stdin, cwd):
        sent.append(stdin)
        return _cli_error("Invalid API key · Please run /login", None)

    jobs = [(f"206:d{i}", "SYS", f"doc {i}") for i in range(200)]
    _, info = J.judge_many(jobs, tmp_path / "j.jsonl", workers=1, runner=runner, log=lambda s: None, abort_after_limit_errors=5)
    assert info["aborted"] and len(sent) == 5


# ---------------------------------------------------------------- 5: the README names the full-suite command


def test_readme_gives_the_full_suite_command():
    readme = (ROOT / "README.md").read_text()
    assert "uv sync --extra dev --extra dense --extra track --extra claude" in readme


# ---------------------------------------------------------------- desk review of the fix diff (c7aa417..4724fb4)


def test_heldout_refuses_a_torn_tuning_results_file(cworld):
    """A tune run killed while writing its results file: a clear refusal, not a traceback."""
    from cull import cli

    tmp, state = cworld
    cli.main(["claude-run", "--phase", "tune", "--round", "0", "--workers", "2"])
    f = tmp / "results" / "claude_tune_r0.json"
    raw = f.read_bytes()
    f.write_bytes(raw[: len(raw) // 2])
    with pytest.raises(SystemExit) as e:
        cli.main(["claude-run", "--phase", "heldout", "--round", "0", "--workers", "2"])
    assert "round 0" in str(e.value.code)
    assert _vault_state(tmp) == "sealed"


def test_results_files_are_written_atomically(cworld, monkeypatch):
    import os

    from cull import cli

    replaced = []
    real = os.replace
    monkeypatch.setattr(os, "replace", lambda a, b: (replaced.append(Path(b).name), real(a, b)))
    cli.main(["claude-run", "--phase", "tune", "--round", "0", "--workers", "2"])
    assert "claude_tune_r0.json" in replaced


@pytest.mark.parametrize("text", ["TypeError at cli.js:403:12", "read 401 bytes", "line 403"])
def test_a_bare_401_or_403_in_other_text_is_not_auth(text):
    from cull.contenders import claude_judge as J

    assert J._kind(text) == "other", text


def test_fetch_writes_the_digests_even_when_they_do_not_match(tmp_path):
    """The failing digests land in SHA256SUMS, not only on stdout: no stale file from an earlier run."""
    scripts, data, raw, env = _fetch_env(tmp_path)
    (data / "SHA256SUMS").write_text("stale\n")
    (raw / "seed.csv").write_bytes(b"tampered\n")
    r = _fetch(scripts, data, env)
    assert r.returncode != 0
    sums = (data / "SHA256SUMS").read_text()
    want = hashlib.sha256(b"tampered\n").hexdigest()
    assert f"{want}  seed.csv" in sums
