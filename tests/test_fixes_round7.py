"""Tests for the seventh round (blind whole-tree review of 4d465c8): error classification matches
limit and login codes in a status context or as whole words, not as fragments of other text; the
dos2unix fallback converts file arguments in place as well as stdin. Each was shown failing against
the code before its fix (verification/results/fixes.md, round 7). No network, model or real data."""

from __future__ import annotations

import json

import pytest
from test_fixes_round6 import _toolkit

from cull import nist


def _cli_error(result, status):
    return json.dumps({"type": "result", "subtype": "error", "is_error": True, "api_error_status": status,
                       "result": result, "usage": {}})


# ---------------------------------------------------------------- 1: fragments are not limits or logins

CRASHES = ["TypeError at cli.js:4291:12", "read 1529 bytes", "Cannot find module author-utils",
           "TypeError at src/rate_limit.js:12", "TypeError: Cannot read properties of undefined (reading 'authorization')"]


@pytest.mark.parametrize("text", CRASHES)
def test_a_code_crash_naming_429_529_or_auth_in_passing_is_other(text):
    from cull.contenders import claude_judge as J

    assert J._kind(text) == "other", text
    assert J.parse_reply(_cli_error(text, None)).error == "cli_error:other", text


@pytest.mark.parametrize("text", CRASHES)
def test_a_repeated_code_crash_does_not_stop_the_queue(tmp_path, text):
    from cull.contenders import claude_judge as J

    sent = []

    def runner(argv, stdin, cwd):
        sent.append(stdin)
        return _cli_error(text, None)

    jobs = [(f"206:d{i}", "SYS", f"doc {i}") for i in range(12)]
    res, info = J.judge_many(jobs, tmp_path / "j.jsonl", workers=1, runner=runner, log=lambda s: None,
                             abort_after_limit_errors=5)
    assert not info["aborted"], (text, info)
    assert len(sent) == 12


@pytest.mark.parametrize(("result", "status", "kind"), [
    ("API Error: Rate limit reached", 429, "rate_limit"),
    ("Claude usage limit reached", None, "usage_limit"),
    ("Request failed", 429, "429"),
    ("Request failed", 529, "529"),
    ("API Error: 429 Too Many Requests", None, "429"),
    ("API Error: 529 {\"type\":\"error\"}", None, "529"),
    ("API Error: Overloaded", 529, "overloaded"),
    ("Invalid API key · Please run /login", None, "auth"),
    ("Invalid API key - auth failed", None, "auth"),
    ("Not logged in · Please run /login", None, "auth"),
    ("OAuth token has expired", None, "auth"),
    ("authentication_error", None, "auth"),
    ("API Error: 401 Unauthorized", None, "auth"),
])
def test_real_limit_and_login_messages_still_stop(result, status, kind):
    """Guard: the limit and login wordings the runner has met are classified as before."""
    from cull.contenders import claude_judge as J

    assert J.parse_reply(_cli_error(result, status)).error == f"cli_error:{kind}", (result, status)


# ---------------------------------------------------------------- 2: the dos2unix fallback


def test_the_dos2unix_fallback_converts_files_in_place_and_stdin(tmp_path, monkeypatch):
    real_which = nist.shutil.which
    monkeypatch.setattr(nist.shutil, "which", lambda name, *a, **k: None if name == "dos2unix" else real_which(name, *a, **k))
    script = (
        "#!/bin/bash\nB=$2\n"
        "printf 'a\\r\\nb\\r\\n' > f1; printf 'c\\r\\n' > f2\n"
        "dos2unix f1 f2 < /dev/null\n"
        "cat f1 f2 > $B.table\n"
        "printf 'd\\r\\n' | dos2unix >> $B.table\n"
    )
    raw, qrels, run, work = _toolkit(tmp_path, monkeypatch, script)
    assert nist.run_toolkit(raw, qrels, run, work).read_bytes() == b"a\nb\nc\nd\n"


# ---------------------------------------------------------------- desk review of the round-7 diff

LIMIT_WORDINGS = [
    ("Request failed with status code 429", "429"),
    ("HTTP 429 Too Many Requests", "429"),
    ("Error: 429", "429"),
    ("API Error (429 Too Many Requests)", "429"),
    ("error 529", "529"),
    ("status_code: 529", "529"),
    ("Too Many Requests", "429"),
    ("rate_limit_error", "rate_limit"),
    ("statusCode: 429", "429"),
    ('{"status":429,"error":"x"}', "429"),
    ("HTTP/2 529", "529"),
]


@pytest.mark.parametrize(("text", "kind"), LIMIT_WORDINGS)
def test_text_only_limit_wordings_still_stop(text, kind):
    """The CLI runner classifies stdout+stderr with no status: these wordings are limits."""
    from cull.contenders import claude_judge as J

    assert J._kind(text) == kind, text
    assert any(k in kind for k in J.STOP_KINDS), kind


@pytest.mark.parametrize("status", ["429", "529"])
def test_a_limit_status_given_as_a_string_still_stops(status):
    from cull.contenders import claude_judge as J

    assert J.parse_reply(_cli_error("Request failed", status)).error == f"cli_error:{status}"


@pytest.mark.parametrize("text", ["Authorization failed", "Failed to authenticate"])
def test_authorization_wordings_are_auth(text):
    from cull.contenders import claude_judge as J

    assert J._kind(text) == "auth", text


def test_a_malformed_string_status_does_not_crash():
    from cull.contenders import claude_judge as J

    assert J.parse_reply(_cli_error("Request failed", "\u00b2")).error == "cli_error:other"


# ---------------------------------------------------------------- third desk review of round 7


@pytest.mark.parametrize(("text", "kind"), [
    ("rate_limit_exceeded", "rate_limit"),
    ("Error code: rate_limit_exceeded", "rate_limit"),
    ("rate_limited", "rate_limit"),
    ("Missing Authorization header", "auth"),
    ("Authorization: Bearer invalid", "auth"),
    ("Please authenticate", "auth"),
    ("Could not authenticate", "auth"),
    ("authorisation failed", "auth"),
])
def test_standalone_rate_limit_and_authorization_words_still_stop(text, kind):
    from cull.contenders import claude_judge as J

    assert J._kind(text) == kind, text


@pytest.mark.parametrize("text", ["TypeError at src/rate_limit.js:12", "ModuleNotFoundError: rate_limiter.py",
                                  "TypeError: Cannot read properties of undefined (reading 'authorization')",
                                  "at lib/authenticate.js:7"])
def test_the_words_inside_paths_and_identifiers_are_not_stops(text):
    from cull.contenders import claude_judge as J

    assert J._kind(text) == "other", text
