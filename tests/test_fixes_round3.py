"""Tests for the third review round (blind whole-tree review of 7ed8369). Each was shown
failing against the code before its fix (verification/results/fixes.md).
No network, no real data, no model."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

import numpy as np
import pytest

from cull import estimator as E

ROOT = Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------- 1, 2: README command order


def _run_lines():
    text = (ROOT / "README.md").read_text()
    block = text.split("## Run", 1)[1].split("```bash", 1)[1].split("```", 1)[0]
    return [ln.strip() for ln in block.splitlines() if ln.strip().startswith("uv run python -m cull")]


def _index(lines, pattern):
    hits = [i for i, ln in enumerate(lines) if re.search(pattern, ln)]
    assert hits, pattern
    return hits[0]


def test_readme_freezes_the_bands_before_the_test_phase():
    lines = _run_lines()
    assert _index(lines, r"cull hybrid-freeze\b") < _index(lines, r"claude-run --phase test\b")


def test_readme_scores_claude_before_compare():
    lines = _run_lines()
    assert _index(lines, r"cull claude-scores\b") < _index(lines, r"cull compare\b")
    assert _index(lines, r"cull hybrid\b(?!-)") < _index(lines, r"cull compare\b")


# ---------------------------------------------------------------- 2: compare names what it skipped


def test_compare_names_the_contenders_it_skipped_on_stderr(tmp_path, monkeypatch, capsys):
    pytest.importorskip("mlflow")
    from test_compare import _run

    _run(tmp_path, monkeypatch, 5)  # bm25, linear, dense and the five seeds; no claude, hybrids or dense-chunked
    err = capsys.readouterr().err
    for n in ("claude", "hybrid-5pct", "hybrid-10pct", "dense-chunked", "crossenc-first"):
        assert n in err, n
    assert "bm25" not in err.split("skipped", 1)[-1]


# ---------------------------------------------------------------- 3, 5, 6, 7: claude-run


@pytest.fixture
def cworld(tmp_path, monkeypatch):
    pytest.importorskip("judge_kit")
    pytest.importorskip("mlflow")
    import pandas as pd

    from cull import cli, track
    from cull import data as D
    from cull.contenders import claude_judge as J
    from test_claude_judge import fake_reply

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


def _through_heldout(cli):
    cli.main(["claude-run", "--phase", "tune", "--round", "0", "--workers", "2"])
    cli.main(["claude-run", "--phase", "heldout", "--round", "0", "--workers", "2"])


def test_test_phase_refuses_when_qrels_changed_after_the_freeze(cworld):
    from cull import cli

    tmp, state = cworld
    _through_heldout(cli)
    cli.main(["hybrid-freeze"])
    rec = json.loads((tmp / "judge" / "hybrid_bands.json").read_text())
    q = tmp / "raw" / "qrels.t10legallearn"
    assert rec["qrels_sha256"] == hashlib.sha256(q.read_bytes()).hexdigest()
    lines = q.read_text().splitlines(keepends=True)
    q.write_text("".join(lines[:-1]))  # one judgment dropped
    before = len(state["calls"])
    with pytest.raises(SystemExit) as e:
        cli.main(["claude-run", "--phase", "test", "--round", "0", "--past-usage-check", "--workers", "2"])
    assert e.value.code not in (0, None) and "qrels" in str(e.value.code)
    assert len(state["calls"]) == before


def test_test_phase_refuses_a_frozen_record_without_the_qrels_digest(cworld):
    from cull import cli

    tmp, state = cworld
    _through_heldout(cli)
    cli.main(["hybrid-freeze"])
    p = tmp / "judge" / "hybrid_bands.json"
    rec = json.loads(p.read_text())
    rec.pop("qrels_sha256", None)
    p.write_text(json.dumps(rec))
    before = len(state["calls"])
    with pytest.raises(SystemExit) as e:
        cli.main(["claude-run", "--phase", "test", "--round", "0", "--past-usage-check", "--workers", "2"])
    assert "re-freeze" in str(e.value.code) or "hybrid-freeze" in str(e.value.code)
    assert len(state["calls"]) == before


def test_test_phase_refuses_when_the_bands_file_changed(cworld):
    from cull import cli

    tmp, state = cworld
    _through_heldout(cli)
    cli.main(["hybrid-freeze"])
    p = tmp / "judge" / "hybrid_bands.json"
    rec = json.loads(p.read_text())
    rec["config"]["cut"] = 19_999
    p.write_text(json.dumps(rec))
    with pytest.raises(SystemExit) as e:
        cli.main(["claude-run", "--phase", "test", "--round", "0", "--past-usage-check", "--workers", "2"])
    assert e.value.code not in (0, None)


def test_heldout_refused_for_a_round_not_fully_judged(cworld):
    from cull import cli

    tmp, state = cworld
    state["bad"] = {f"206:3.206.{i}" for i in range(5)}  # seed documents that always fail (some are in the tune split)
    with pytest.raises(SystemExit):
        cli.main(["claude-run", "--phase", "tune", "--round", "0", "--workers", "2"])
    out = json.loads((tmp / "results" / "claude_tune_r0.json").read_text())
    if out["items_without_judgment"] == 0:
        pytest.skip("the failing id is not in the tuning sample")
    before = len(state["calls"])
    with pytest.raises(SystemExit) as e:
        cli.main(["claude-run", "--phase", "heldout", "--round", "0", "--workers", "2"])
    assert "without a judgment" in str(e.value.code) or "not fully judged" in str(e.value.code)
    assert len(state["calls"]) == before
    from judge_kit import Vault

    assert Vault(tmp / "judge" / "vault-206").current().state == "sealed"  # nothing frozen or opened


def _heldout_result(tmp):
    return json.loads((tmp / "results" / "claude_heldout_r0.json").read_text())


def test_heldout_rerun_recovers_from_a_torn_labels_file(cworld):
    from cull import cli

    tmp, state = cworld
    _through_heldout(cli)
    want = _heldout_result(tmp)["agreement"]
    lpath = tmp / "judge" / "heldout_labels_r0.json"
    raw = lpath.read_bytes()
    lpath.write_bytes(raw[: len(raw) // 2])  # torn mid-write
    cli.main(["claude-run", "--phase", "heldout", "--round", "0"])
    assert _heldout_result(tmp)["agreement"] == want
    assert json.loads(lpath.read_text()) == json.loads(raw)


def test_heldout_rerun_recovers_labels_lost_after_an_open(cworld):
    """A crash between a vault's open and the labels write: the set is spent, its labels unsaved."""
    from cull import cli

    tmp, state = cworld
    _through_heldout(cli)
    want = _heldout_result(tmp)["agreement"]
    lpath = tmp / "judge" / "heldout_labels_r0.json"
    full = json.loads(lpath.read_text())
    lpath.write_text(json.dumps({k: v for k, v in full.items() if k.startswith("206:")}))
    cli.main(["claude-run", "--phase", "heldout", "--round", "0"])
    assert _heldout_result(tmp)["agreement"] == want
    assert json.loads(lpath.read_text()) == full


def test_heldout_label_recovery_refuses_a_tampered_vault_file(cworld):
    from cull import cli

    tmp, state = cworld
    _through_heldout(cli)
    lpath = tmp / "judge" / "heldout_labels_r0.json"
    lpath.unlink()
    f = next((tmp / "judge" / "vault-201").glob("gen-*/heldout.json"))
    rec = json.loads(f.read_text())
    k0 = sorted(rec["labels"])[0]
    rec["labels"][k0] = not rec["labels"][k0]
    f.write_text(json.dumps(rec))
    with pytest.raises(SystemExit, match="sealed hashes"):
        cli.main(["claude-run", "--phase", "heldout", "--round", "0"])


def test_heldout_labels_are_written_atomically(cworld, monkeypatch):
    from cull import cli

    tmp, state = cworld
    replaced = []
    real = os.replace
    monkeypatch.setattr(os, "replace", lambda a, b: (replaced.append(Path(b).name), real(a, b)))
    _through_heldout(cli)
    assert "heldout_labels_r0.json" in replaced


def test_usage_check_counts_only_successful_judgments(cworld, monkeypatch):
    from cull import cli

    tmp, state = cworld
    _through_heldout(cli)
    cli.main(["hybrid-freeze"])
    monkeypatch.setattr(cli, "TEST_USAGE_CHECK_CALLS", 10)
    state["bad_first"] = len(state["calls"]) + 10  # the next 10 calls fail (not a limit)
    with pytest.raises(SystemExit):
        cli.main(["claude-run", "--phase", "test", "--round", "0", "--workers", "2"])
    before = len(state["calls"])
    with pytest.raises(SystemExit) as e:
        cli.main(["claude-run", "--phase", "test", "--round", "0", "--workers", "2"])
    assert e.value.code == 3
    assert len(state["calls"]) - before == 10  # the 10 failures don't use up the check


def test_auth_errors_stop_the_queue(tmp_path):
    pytest.importorskip("judge_kit")
    from cull.contenders import claude_judge as J

    sent = []

    def runner(argv, stdin, cwd):
        sent.append(stdin)
        return json.dumps({"type": "result", "subtype": "error", "is_error": True, "result": "Invalid API key - auth failed", "usage": {}})

    jobs = [(f"206:d{i}", "SYS", f"doc {i}") for i in range(200)]
    res, info = J.judge_many(jobs, tmp_path / "j.jsonl", workers=1, runner=runner, log=lambda s: None, abort_after_limit_errors=5)
    assert info["aborted"] and len(sent) == 5


def test_auth_errors_from_the_runner_stop_the_queue(tmp_path):
    pytest.importorskip("judge_kit")
    from cull.contenders import claude_judge as J

    sent = []

    def runner(argv, stdin, cwd):
        sent.append(stdin)
        raise J.RunnerError("exit_1:auth")

    jobs = [(f"206:d{i}", "SYS", f"doc {i}") for i in range(50)]
    _, info = J.judge_many(jobs, tmp_path / "j.jsonl", workers=1, runner=runner, log=lambda s: None, abort_after_limit_errors=5)
    assert info["aborted"] and len(sent) == 5


# ---------------------------------------------------------------- 4: fetch.sh checks the README's digests


FILES = ("edrmv2txt-v2.tar.bz2", "qrels.t10legallearn.gz", "seed.csv", "dolegal10eval", "calc1.c", "calc2.c")
OTHER = ("readme.txt", "t10legallearn-results.zip", "qrels.t10legallearn")


def test_expected_digests_match_the_readme():
    exp = (ROOT / "scripts" / "SHA256SUMS.expected").read_text().split()
    pairs = dict(zip(exp[1::2], exp[0::2], strict=True))
    assert set(pairs) == set(FILES)
    readme = (ROOT / "README.md").read_text()
    for f, h in pairs.items():
        assert f"{h}  {f}" in readme


def _fetch_env(tmp_path, nist_mode="same"):
    """A copy of scripts/ with an expected-digest file for fake data, raw/ pre-filled (so no
    download), and a fake curl on PATH that serves NIST's calc files or fails."""
    if not shutil.which("sha256sum"):
        pytest.skip("sha256sum not installed")
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    shutil.copy(ROOT / "scripts" / "fetch.sh", scripts / "fetch.sh")
    data = tmp_path / "data"
    raw = data / "raw"
    raw.mkdir(parents=True)
    lines = []
    for f in FILES + OTHER:
        (raw / f).write_bytes(f"fake {f}\n".encode())
    for f in FILES:
        lines.append(f"{hashlib.sha256((raw / f).read_bytes()).hexdigest()}  {f}\n")
    (scripts / "SHA256SUMS.expected").write_text("".join(lines))
    nist = tmp_path / "nist"
    nist.mkdir()
    for f in ("calc1.c", "calc2.c"):
        (nist / f).write_bytes((raw / f).read_bytes() if nist_mode == "same" else b"other\n")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    curl = bin_ / "curl"
    body = 'exit 22' if nist_mode == "fail" else 'out=""; while [ $# -gt 0 ]; do case "$1" in -o) out=$2; shift;; http*) url=$1;; esac; shift; done; cp "$NIST_DIR/$(basename "$url")" "$out"'
    curl.write_text(f"#!/usr/bin/env bash\n{body}\n")
    curl.chmod(curl.stat().st_mode | stat.S_IEXEC)
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "NIST_DIR": str(nist)}
    return scripts, data, raw, env


def _fetch(scripts, data, env):
    return subprocess.run(["bash", str(scripts / "fetch.sh"), str(data)], env=env, capture_output=True, text=True, timeout=60)


def test_fetch_passes_when_every_digest_matches(tmp_path):
    scripts, data, raw, env = _fetch_env(tmp_path)
    r = _fetch(scripts, data, env)
    assert r.returncode == 0, r.stderr


def test_fetch_fails_on_a_tampered_file(tmp_path):
    scripts, data, raw, env = _fetch_env(tmp_path)
    (raw / "seed.csv").write_bytes(b"tampered\n")
    r = _fetch(scripts, data, env)
    assert r.returncode != 0
    assert "seed.csv" in r.stdout + r.stderr


def test_fetch_fails_when_nist_differs_from_the_mirror(tmp_path):
    scripts, data, raw, env = _fetch_env(tmp_path, nist_mode="differs")
    r = _fetch(scripts, data, env)
    assert r.returncode != 0 and "DIFFERS" in r.stdout + r.stderr


def test_fetch_fails_when_the_nist_fetch_fails(tmp_path):
    scripts, data, raw, env = _fetch_env(tmp_path, nist_mode="fail")
    r = _fetch(scripts, data, env)
    assert r.returncode != 0


# ---------------------------------------------------------------- 9: one comparison of rank with k, recall in [0, 1]


def test_single_and_paired_paths_agree_at_an_exact_tie_with_k():
    # Two copies of a weight-7/3 document, then three of a relevant weight-7/3 document; k = 7.
    # In exact arithmetic the relevant document's first copy sits at rank 7: inside the budget.
    w = np.array([7 / 3, 7 / 3])
    rel = np.array([0, 1])
    counts = np.array([[2.0, 3.0]])
    idx = np.repeat(np.arange(2), counts[0].astype(int))
    single = E._recall_sorted(w[idx], rel[idx], 7.0)
    paired = E._recall_counts(w, rel, counts, 7.0)[0]
    assert single == paired == pytest.approx(1 / 3)


def test_exact_ties_with_k_count_inside_on_both_paths():
    """Rational weights (N_s / n_s) and a budget equal to an exact rank: the copy-count path
    (paired bootstrap) and the sorted-copies path agree with exact arithmetic."""
    from fractions import Fraction as F

    rng = np.random.default_rng(7)
    fracs = [F(7, 3), F(11, 3), F(13, 7), F(1100, 909), F(5, 1), F(22, 9)]
    for _ in range(3000):
        n = int(rng.integers(2, 8))
        wf = [fracs[int(i)] for i in rng.integers(0, len(fracs), size=n)]
        rel = rng.integers(0, 2, size=n)
        if rel.sum() == 0:
            rel[0] = 1
        c = rng.integers(1, 4, size=n)
        copies = [i for i in range(n) for _ in range(int(c[i]))]
        ranks = np.cumsum([wf[i] for i in copies])  # exact
        k_exact = ranks[int(rng.integers(0, len(ranks)))]
        want = sum(wf[i] * int(rel[i]) for i, r in zip(copies, ranks) if r <= k_exact) / sum(wf[i] * int(rel[i]) for i in copies)
        w = np.array([float(x) for x in wf])
        k = float(k_exact)
        got_counts = E._recall_counts(w, rel, c[None, :].astype(np.float64), k)[0]
        idx = np.array(copies)
        got_sorted = E._recall_sorted(w[idx], rel[idx], k)
        assert got_counts == pytest.approx(float(want), abs=1e-12), (wf, rel.tolist(), c.tolist(), k_exact)
        assert got_sorted == pytest.approx(float(want), abs=1e-12), (wf, rel.tolist(), c.tolist(), k_exact)


def test_recall_is_clamped_to_one():
    # A sum over the documents inside the budget, divided by a sum over all of them taken in
    # another grouping, can land one ulp above 1 when every relevant document is inside.
    rng = np.random.default_rng(0)
    overshoots = 0
    for _ in range(50):
        n = int(rng.integers(9, 300))
        m = int(rng.integers(1, n))
        w = rng.random(n) * 10 + 0.01
        rel = np.zeros(n, dtype=np.int64)
        rel[:m] = rng.integers(0, 2, size=m)
        rel[0] = 1
        k = float(np.cumsum(w)[m - 1]) + 1e-9
        inside = np.cumsum(w) <= k
        overshoots += np.sum(w[inside] * rel[inside]) / np.sum(w * rel) > 1.0  # the unclamped ratio
        assert E._recall_sorted(w, rel, k) <= 1.0
        assert E._recall_counts(w, rel, np.ones((1, n)), k)[0] <= 1.0
    assert overshoots >= 1  # the case is exercised


# ---------------------------------------------------------------- desk review of 31c66c0


def test_hybrid_command_refuses_qrels_changed_after_the_freeze(cworld):
    from cull import cli

    tmp, state = cworld
    _through_heldout(cli)
    cli.main(["hybrid-freeze"])
    q = tmp / "raw" / "qrels.t10legallearn"
    q.write_text("".join(q.read_text().splitlines(keepends=True)[:-1]))
    with pytest.raises(SystemExit, match="qrels"):
        cli.main(["hybrid"])


def test_hybrid_command_accepts_a_record_frozen_before_the_digest(cworld):
    """Runs recorded before the digest existed can still be scored: the check applies when the record holds it."""
    from cull import cli

    tmp, state = cworld
    _through_heldout(cli)
    cli.main(["hybrid-freeze"])
    p = tmp / "judge" / "hybrid_bands.json"
    rec = json.loads(p.read_text())
    rec.pop("qrels_sha256")
    p.write_text(json.dumps(rec))
    with pytest.raises(FileNotFoundError, match="linear-full"):  # past the frozen-record check, to the missing scores
        cli.main(["hybrid"])


def test_frozen_bands_record_fsyncs_its_directory(tmp_path, monkeypatch):
    from cull import hybrid as H

    dirs = []
    real = os.fsync

    def spy(fd):
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            dirs.append(fd)
        return real(fd)

    monkeypatch.setattr(os, "fsync", spy)
    H.freeze_config(tmp_path / "bands.json")
    assert dirs


def test_refreezing_refuses_a_tampered_record(tmp_path):
    """freeze_config's own check (hybrid-freeze run again), apart from check_frozen's."""
    from cull import hybrid as H

    p = tmp_path / "bands.json"
    H.freeze_config(p)
    rec = json.loads(p.read_text())
    rec["config"]["cut"] = 19_999
    p.write_text(json.dumps(rec))
    with pytest.raises(RuntimeError, match="differs"):
        H.freeze_config(p)
