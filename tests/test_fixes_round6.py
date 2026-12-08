"""Tests for the sixth round (claude-security scan of 6367b74, one MEDIUM finding): NIST's
toolkit is checked against the pinned digests before it runs, runs with a private scratch
directory instead of /tmp and a minimal environment, and fetch.sh moves a file that fails its
digest out of raw/. Each was shown failing against the code before its fix
(verification/results/fixes.md, round 6). Fake toolkit files only: no gcc, network or real data."""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

import pytest
from test_fixes_round3 import _fetch, _fetch_env

from cull import nist

ROOT = Path(__file__).resolve().parents[1]


def _toolkit(tmp_path, monkeypatch, script: str, calc1: str = "#!/bin/bash\necho genuine\n"):
    """A fake toolkit in tmp_path/raw, an expected-digest file pinning it, and a run file."""
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "dolegal10eval").write_text(script)
    (raw / "calc1.c").write_text(calc1)
    (raw / "calc2.c").write_text("unused\n")
    sums = tmp_path / "SHA256SUMS.expected"
    sums.write_text("".join(f"{hashlib.sha256((raw / f).read_bytes()).hexdigest()}  {f}\n" for f in nist.TOOLKIT_FILES))
    monkeypatch.setattr(nist, "EXPECTED_SUMS", sums, raising=False)
    qrels = tmp_path / "qrels"
    qrels.write_text("x\n")
    run = tmp_path / "work" / "runA"
    run.parent.mkdir()
    run.write_text("206 Q0 d1 1 1.0 runA\n")
    return raw, qrels, run, tmp_path / "work"


def _plant(path: Path, text: str) -> None:
    """A file another local user left in /tmp: present, and not writable by us."""
    path.write_text(text)
    path.chmod(0o555)


def test_planted_tmp_files_are_never_used(tmp_path, monkeypatch):
    """The published script compiles to and reads fixed /tmp paths. A file planted there by another
    user (not writable by us, so the script's own write fails) must never be run or read."""
    u = uuid.uuid4().hex
    calc, pre = Path(f"/tmp/cull-r6-{u}-calc1"), Path(f"/tmp/cull-r6-{u}-pre")
    script = (
        "#!/bin/bash\n"
        "B=$2\n"
        f"cp calc1.c {calc} 2>/dev/null; chmod +x {calc} 2>/dev/null\n"  # stands in for gcc -o /tmp/calc1
        f"echo genuine-pre > {pre} 2>/dev/null\n"
        f"{calc} > $B.table\n"
        f"cat {pre} >> $B.table\n"
    )
    raw, qrels, run, work = _toolkit(tmp_path, monkeypatch, script)
    original = (raw / "dolegal10eval").read_bytes()
    try:
        _plant(calc, "#!/bin/bash\necho PLANTED\n")
        _plant(pre, "TAMPERED\n")
        table = nist.run_toolkit(raw, qrels, run, work)
        assert table.read_text() == "genuine\ngenuine-pre\n"
    finally:
        for p in (calc, pre):
            if p.exists():
                p.unlink()
    assert (raw / "dolegal10eval").read_bytes() == original  # the download is never edited
    assert b"/tmp/" not in (work / "dolegal10eval").read_bytes()


def test_scratch_dir_is_private_and_inside_the_workdir(tmp_path, monkeypatch):
    script = "#!/bin/bash\nB=$2\nstat -c %a /tmp/ > $B.table\nreadlink -f /tmp/ >> $B.table\n"
    raw, qrels, run, work = _toolkit(tmp_path, monkeypatch, script)
    mode, where = nist.run_toolkit(raw, qrels, run, work).read_text().split()
    assert mode == "700"
    assert Path(where).parent == work.resolve()


def test_a_script_still_naming_tmp_after_the_rewrite_is_refused(tmp_path, monkeypatch):
    """Only "/tmp/" paths are rewritten; a bare /tmp (cd /tmp) would escape the scratch dir."""
    script = "#!/bin/bash\ntouch ran\ncd /tmp\nB=$2\necho ok > $OLDPWD/$B.table\n"
    raw, qrels, run, work = _toolkit(tmp_path, monkeypatch, script)
    with pytest.raises(Exception, match="/tmp"):
        nist.run_toolkit(raw, qrels, run, work)
    assert not (work / "ran").exists()


@pytest.mark.parametrize("name", ["calc1.c", "dolegal10eval"])
def test_a_tampered_toolkit_file_is_refused(tmp_path, monkeypatch, name):
    script = "#!/bin/bash\ntouch ran\nB=$2\necho ok > $B.table\n"
    raw, qrels, run, work = _toolkit(tmp_path, monkeypatch, script)
    with open(raw / name, "a") as f:
        f.write("echo extra\n")
    with pytest.raises(Exception, match=name):
        nist.run_toolkit(raw, qrels, run, work)
    assert not (work / "ran").exists()


def test_the_toolkit_is_refused_without_the_pinned_digests(tmp_path, monkeypatch):
    script = "#!/bin/bash\ntouch ran\nB=$2\necho ok > $B.table\n"
    raw, qrels, run, work = _toolkit(tmp_path, monkeypatch, script)
    monkeypatch.setattr(nist, "EXPECTED_SUMS", tmp_path / "missing" / "SHA256SUMS.expected", raising=False)
    with pytest.raises(Exception, match="SHA256SUMS.expected"):
        nist.run_toolkit(raw, qrels, run, work)
    assert not (work / "ran").exists()


def test_the_pinned_digests_are_found_in_the_repo():
    assert Path(nist.EXPECTED_SUMS).resolve() == (ROOT / "scripts" / "SHA256SUMS.expected").resolve()
    assert Path(nist.EXPECTED_SUMS).is_file()


def test_the_toolkit_gets_a_minimal_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("CULL_R6_PLANTED_SECRET", "s3cret")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "s3cret")
    script = (
        "#!/bin/bash\nB=$2\n"
        'echo "secret=${CULL_R6_PLANTED_SECRET:-absent} token=${CLAUDE_CODE_OAUTH_TOKEN:-absent} lc=$LC_ALL" > $B.table\n'
    )
    raw, qrels, run, work = _toolkit(tmp_path, monkeypatch, script)
    out = nist.run_toolkit(raw, qrels, run, work).read_text()
    assert out == "secret=absent token=absent lc=C\n"


# ---------------------------------------------------------------- fetch.sh: a failing file leaves raw/


@pytest.mark.parametrize("name", ["seed.csv", "calc1.c"])
def test_fetch_moves_a_file_that_fails_its_digest_out_of_raw(tmp_path, name):
    scripts, data, raw, env = _fetch_env(tmp_path)
    (raw / name).write_bytes(b"tampered\n")
    r = _fetch(scripts, data, env)
    assert r.returncode == 1
    assert not (raw / name).exists()
    assert (raw / "rejected" / name).read_bytes() == b"tampered\n"
    assert (raw / "dolegal10eval").exists()  # files that passed stay where they are
    want = hashlib.sha256(b"tampered\n").hexdigest()
    assert f"{want}  {name}" in (data / "SHA256SUMS").read_text()


def test_readme_claude_extras_keep_dev():
    """The claude-pilot note's sync line must keep the dev extra, or a later `uv run pytest` fails."""
    readme = (ROOT / "README.md").read_text()
    i = readme.index("cull claude-pilot")
    note = readme[i : readme.index("\n", readme.index("CULL_CLAUDE_BIN", i))]
    assert "--extra dev" in note or "in addition" in note



# ---------------------------------------------------------------- desk review of the round-6 diff


def test_bm25_refuses_a_tampered_toolkit_before_any_work(tmp_path, monkeypatch):
    """The digest check runs first and exits with a message, not a traceback after the index build."""
    from cull import cli

    raw, qrels, run, work = _toolkit(tmp_path, monkeypatch, "#!/bin/bash\n")
    (raw / "calc2.c").write_text("tampered\n")
    monkeypatch.setenv("CULL_DATA", str(tmp_path))  # no qrels, seed or corpus: any other work fails first
    with pytest.raises(SystemExit, match="calc2.c"):
        cli.main(["bm25"])


def test_fetch_removes_the_decompressed_qrels_when_a_digest_fails(tmp_path):
    """raw/qrels.t10legallearn comes only from a verified .gz; after a failed check none is left in raw/."""
    scripts, data, raw, env = _fetch_env(tmp_path)
    assert (raw / "qrels.t10legallearn").exists()
    (raw / "qrels.t10legallearn.gz").write_bytes(b"tampered\n")
    r = _fetch(scripts, data, env)
    assert r.returncode == 1
    assert not (raw / "qrels.t10legallearn").exists()
    assert (raw / "rejected" / "qrels.t10legallearn.gz").exists()
