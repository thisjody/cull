"""Contender 4 (Claude via `claude -p` on the subscription) and the step-9 pilot.
No network, no real model: the CLI is replaced by a fake runner. No real data."""

from __future__ import annotations

import json

import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

pytest.importorskip("judge_kit")

from cull.contenders import claude_judge as J  # noqa: E402
from cull.contenders.linear import LeakageError  # noqa: E402

SENTINEL = "ZQXJ-EMAIL-TEXT-SENTINEL"


def fake_reply(responsive=True, confidence=80, reason="It concerns the request.", input_tokens=900, output_tokens=40, is_error=False, result=None,
               cache_read=0, cache_creation=0):
    body = result if result is not None else json.dumps({"responsive": responsive, "confidence": confidence, "reason": reason})
    return json.dumps({
        "type": "result", "subtype": "success" if not is_error else "error", "is_error": is_error, "api_error_status": None,
        "result": body, "duration_ms": 1500, "duration_api_ms": 1200, "num_turns": 1,
        "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens, "cache_read_input_tokens": cache_read,
                  "cache_creation_input_tokens": cache_creation, "output_tokens_details": {"thinking_tokens": 0}},
        "modelUsage": {J.MODEL: {"inputTokens": input_tokens, "outputTokens": output_tokens, "thinkingTokens": 0}},
    })


# ---------------------------------------------------------------- the call


def test_argv_replaces_the_system_prompt_and_turns_tools_off():
    a = J.argv("SYSTEM TEXT")
    assert a[:2] == ["claude", "-p"]
    assert a[a.index("--system-prompt") + 1] == "SYSTEM TEXT"
    assert a[a.index("--tools") + 1] == ""
    assert a[a.index("--model") + 1] == "claude-sonnet-5-5"
    assert a[a.index("--effort") + 1] == "low"
    assert a[a.index("--output-format") + 1] == "json"
    for flag in ("--strict-mcp-config", "--no-session-persistence", "--setting-sources"):
        assert flag in a
    assert "--append-system-prompt" not in a


def test_document_goes_on_stdin_not_argv():
    seen = {}

    def runner(argv, stdin, cwd):
        seen["argv"], seen["stdin"] = argv, stdin
        return fake_reply()

    J.judge_one("SYS", "the document " + SENTINEL, runner=runner)
    assert SENTINEL in seen["stdin"]
    assert not any(SENTINEL in x for x in seen["argv"])


def test_system_prompt_has_rubric_request_and_definitions_only_for_201():
    s201, s202 = J.system_prompt(201), J.system_prompt(202)
    for s in (s201, s202):
        assert J.RUBRIC in s
    assert "Prepay Transactions" in s201 and "Prepay Transactions" not in s202
    assert "FAS 140" in s202


@pytest.mark.parametrize(
    "result,ok",
    [
        ('{"responsive": true, "confidence": 90, "reason": "x"}', True),
        ('```json\n{"responsive": false, "confidence": 12, "reason": "x"}\n```', True),
        ('{"responsive": "yes", "confidence": 90, "reason": "x"}', False),
        ('{"responsive": true, "confidence": 140, "reason": "x"}', False),
        ('{"responsive": true, "reason": "x"}', False),
        ("I cannot decide.", False),
    ],
)
def test_parse_reply(result, ok):
    j = J.parse_reply(fake_reply(result=result))
    assert (j.error is None) == ok
    if ok:
        assert isinstance(j.responsive, bool) and 0 <= j.confidence <= 100


def test_parse_reply_records_usage_and_cli_errors():
    j = J.parse_reply(fake_reply(input_tokens=1234, output_tokens=55))
    assert j.input_tokens == 1234 and j.output_tokens == 55 and j.thinking_tokens == 0
    e = J.parse_reply(fake_reply(is_error=True))
    assert e.error is not None
    bad = J.parse_reply("not json at all")
    assert bad.error is not None


def test_score_ranks_by_confidence_in_responsive():
    assert J.score(True, 90) == 90 and J.score(False, 90) == 10 and J.score(True, 50) == J.score(False, 50)


# ---------------------------------------------------------------- pilot ids: tune split only


def _labels(n=60, seed=0):
    import random

    r = random.Random(seed)
    return {f"{t}:3.{i}.X": r.random() < 0.4 for t in (206, 201, 202) for i in range(n)}


@settings(max_examples=60, deadline=None)
@given(st.integers(0, 10_000), st.integers(6, 60))
def test_pilot_never_draws_a_heldout_id(seed, n_pilot):
    labels = _labels(seed=seed)
    heldout = {k for i, k in enumerate(sorted(labels)) if i % 3 == 0}
    tune = {k: v for k, v in labels.items() if k not in heldout}
    ids = J.pilot_ids(tune, n_pilot, seed=seed)
    assert len(ids) == min(n_pilot, len(tune))
    assert not set(ids) & heldout
    assert len(set(ids)) == len(ids)


def test_pilot_is_stratified_by_request_and_label():
    labels = _labels()
    ids = J.pilot_ids(labels, 50, seed=1)
    per = pd.Series([(i.split(":")[0], labels[i]) for i in ids]).value_counts()
    assert set(per.index) == {(t, v) for t in ("206", "201", "202") for v in (True, False)}
    assert per.max() - per.min() <= 1


def test_check_pilot_refuses_heldout_ids():
    with pytest.raises(LeakageError):
        J.check_pilot(["206:a", "206:b"], heldout={"206:b"})
    J.check_pilot(["206:a"], heldout={"206:b"})


# ---------------------------------------------------------------- the pilot run, with a fake CLI


def test_pilot_run_counts_agreement_and_never_writes_text(tmp_path):
    texts = {f"206:d{i}": f"memo {i} " + SENTINEL for i in range(6)}
    labels = {k: i % 2 == 0 for i, k in enumerate(sorted(texts))}
    calls = []

    def runner(argv, stdin, cwd):
        calls.append(argv)
        if stdin.strip() == "DOCUMENT:\n.":  # overhead baseline call
            return fake_reply(input_tokens=400, output_tokens=30)
        i = int(stdin.split("memo ")[1].split()[0])
        return fake_reply(responsive=i % 2 == 0 or i == 5, confidence=70, input_tokens=400 + 100 * i, reason="REASONMARK " + SENTINEL)

    out = J.run_pilot(texts, labels, repeats=2, workers=2, runner=runner, log=lambda s: None)
    assert out["calls"] == 12 and out["errors"] == 0
    assert out["self_agreement"]["k"] == 6 and out["self_agreement"]["n"] == 6
    assert out["label_agreement"]["run1"]["k"] == 5  # d5 judged responsive, labelled not
    assert out["overhead_tokens"] == 400 - J.BASELINE_TEXT_TOKENS
    assert out["doc_tokens"]["mean"] > 0
    dumped = json.dumps(out)
    assert SENTINEL not in dumped
    assert "reason" not in dumped and "REASONMARK" not in dumped  # reasons never leave the judgments file


def test_cut_at_cap_keeps_text_up_to_the_last_window():
    from cull import chunking

    class Tok:  # one token per 3-character word
        def __call__(self, texts, **k):
            ids, offs = [], []
            for t in texts:
                n = len(t) // 3
                ids.append(list(range(n)))
                offs.append([(3 * i, 3 * i + 2) for i in range(n)])
            return {"input_ids": ids, "offset_mapping": offs}

    short = "ab " * 5
    long = "ab " * 100
    a, b = J.cut_at_cap(Tok(), [short, long], length=10, max_windows=2)
    assert a == short[: 3 * 4 + 2]
    stride = chunking.stride(10)
    assert b == long[: 3 * (stride + 10 - 1) + 2]


def test_seal_vaults_then_reuse_and_refuse_a_different_split(tmp_path):
    from cull import cli

    rows = [(f"3.{i}.X", t, int(i % 3 == 0)) for t in (206, 201, 202) for i in range(30)]
    seed = pd.DataFrame({"docid_2009": [r[0] for r in rows], "topic": [r[1] for r in rows], "label": [r[2] for r in rows], "docid": [r[0] for r in rows]})
    a = cli._seal_vaults(seed, tmp_path)
    b = cli._seal_vaults(seed, tmp_path)  # reuse, not a second seal
    for t in (206, 201, 202):
        assert a[t]["manifest_hash"] == b[t]["manifest_hash"]
        assert not set(a[t]["tune"]) & a[t]["heldout"]
        assert len(a[t]["heldout"]) == 12  # 40% of 30
    changed = seed.copy()
    changed.loc[changed["docid"] == "3.1.X", "label"] = 1
    with pytest.raises(SystemExit):
        cli._seal_vaults(changed, tmp_path)


def test_prompt_tokens_include_the_cached_parts():
    """The CLI caches the prompt: input_tokens is only the uncached tail (2 on the real pilot)."""
    j = J.parse_reply(fake_reply(input_tokens=2, cache_read=900, cache_creation=300))
    assert j.prompt_tokens == 1202


def test_pilot_doc_tokens_count_cached_prompt(tmp_path):
    texts = {"206:d0": "memo 0", "206:d1": "memo 1"}
    labels = {"206:d0": True, "206:d1": False}

    def runner(argv, stdin, cwd):
        if stdin.strip() == "DOCUMENT:\n.":
            return fake_reply(input_tokens=400)  # too small to cache
        return fake_reply(input_tokens=2, cache_creation=1500, cache_read=0)

    out = J.run_pilot(texts, labels, repeats=1, workers=1, runner=runner, log=lambda s: None)
    assert out["doc_tokens"]["mean"] == 1502 - (400 - J.BASELINE_TEXT_TOKENS)
