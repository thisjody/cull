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
    j = J.parse_reply(fake_reply(result=result), accept_v0=True)  # the pilot's (v0) reply shape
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


# ---------------------------------------------------------------- review fixes (B, K, O, N, G)


def test_judge_many_appends_fsyncs_and_resumes(tmp_path):
    path = tmp_path / "j.jsonl"
    calls = []

    def runner(argv, stdin, cwd):
        calls.append(stdin)
        return fake_reply(result='{"likelihood": 70, "reason": "r"}')

    jobs = [(f"206:d{i}", "SYS", f"doc {i}") for i in range(5)]
    res, info = J.judge_many(jobs, path, workers=2, runner=runner, max_new=3, log=lambda s: None)
    assert info["new_calls"] == 3 and len(path.read_text().splitlines()) == 3
    res, info = J.judge_many(jobs, path, workers=2, runner=runner, log=lambda s: None)
    assert info["new_calls"] == 2 and len(calls) == 5  # resumed: only the two left
    assert set(res) == {k for k, _, _ in jobs}


def test_one_bad_call_is_recorded_and_skipped_and_retried_on_resume(tmp_path):
    path = tmp_path / "j.jsonl"
    state = {"fail": True}

    def runner(argv, stdin, cwd):
        if "doc 2" in stdin and state["fail"]:
            raise UnicodeEncodeError("utf-8", "x", 0, 1, "bad")
        if "doc 3" in stdin:
            return "[]"  # JSON, but not an object
        return fake_reply(result='{"likelihood": 10, "reason": "r"}')

    jobs = [(f"206:d{i}", "SYS", f"doc {i}") for i in range(5)]
    res, _ = J.judge_many(jobs, path, workers=3, runner=runner, log=lambda s: None)
    assert res["206:d2"].error == "exception:UnicodeEncodeError"
    assert res["206:d3"].error == "cli_output_not_object"
    assert sum(r.error is None for r in res.values()) == 3
    state["fail"] = False
    res, info = J.judge_many(jobs, path, workers=3, runner=runner, log=lambda s: None)
    assert info["new_calls"] == 2 and res["206:d2"].error is None


def test_load_judgments_skips_a_torn_last_line(tmp_path):
    path = tmp_path / "j.jsonl"
    path.write_text(json.dumps({"key": "a", "likelihood": 5.0, "responsive": False}) + "\n" + '{"key": "b", "likel')
    assert set(J.load_judgments(path)) == {"a"}


def test_reported_model_other_than_the_pin_is_an_error():
    reply = json.loads(fake_reply(result='{"likelihood": 90, "reason": "r"}'))
    reply["modelUsage"] = {"claude-haiku-4-5": {}}
    j = J.parse_reply(json.dumps(reply))
    assert j.error == "model_mismatch" and j.model == "claude-haiku-4-5" and j.likelihood is None


def test_thinking_tokens_unknown_when_not_reported():
    reply = json.loads(fake_reply())
    del reply["usage"]["output_tokens_details"]
    j = J.parse_reply(json.dumps(reply))
    assert j.thinking_tokens is None
    u = J.usage_summary([j])
    assert u["thinking_tokens_total"] is None and u["thinking_tokens_reported_by"] == 0


def test_pilot_writes_reasons_only_to_the_judgments_file_and_counts_baselines(tmp_path):
    path = tmp_path / "pilot.jsonl"
    texts = {f"206:d{i}": f"memo {i}" for i in range(4)}
    labels = {k: i % 2 == 0 for i, k in enumerate(sorted(texts))}

    def runner(argv, stdin, cwd):
        if stdin.strip() == "DOCUMENT:\n.":
            return fake_reply(input_tokens=400)
        return fake_reply(responsive=True, confidence=60, reason="REASONMARK")

    out = J.run_pilot(texts, labels, repeats=2, workers=2, runner=runner, judgments_path=path, log=lambda s: None)
    lines = path.read_text().splitlines()
    assert len(lines) == 2 + 8  # two baselines, then every judgment
    assert sum("REASONMARK" in ln for ln in lines) == 8
    assert "REASONMARK" not in json.dumps(out)
    assert out["baseline_calls"] == 2 and out["baseline_errors"] == 0


def test_failed_baseline_is_reported_not_silent(tmp_path):
    texts = {"206:d0": "memo 0"}

    def runner(argv, stdin, cwd):
        if stdin.strip() == "DOCUMENT:\n.":
            raise OSError("boom")
        return fake_reply()

    out = J.run_pilot(texts, {"206:d0": True}, repeats=1, workers=1, runner=runner, log=lambda s: None)
    assert out["baseline_errors"] == 2 and out["overhead_tokens"] is None and out["doc_tokens"] == {"n": 0}


# ---------------------------------------------------------------- rubric v1


def test_rubric_v1_uses_the_complaints_wording_and_asks_for_a_likelihood():
    r = J.rubric_for_round(0)
    assert "Volteron Corporation" in r
    assert J.DEFINITION_DEFENDANT in r
    assert "In this collection, the Company is Enron Corp." in r
    assert '"likelihood": 0-100' in r and '"responsive"' not in r
    assert J.SHARES_WORDS[0] in r
    with pytest.raises(KeyError):
        J.rubric_for_round(99)


@pytest.mark.parametrize("lk,resp,err", [(50, True, None), (49.5, False, None), (0, False, None), (100, True, None), (101, None, "reply_likelihood_invalid"), ("70", None, "reply_likelihood_invalid"), (True, None, "reply_likelihood_invalid")])
def test_likelihood_reply(lk, resp, err):
    j = J.parse_reply(fake_reply(result=json.dumps({"likelihood": lk, "reason": "r"})))
    assert j.error == err and j.responsive == resp
    if err is None:
        assert j.likelihood == float(lk)


def test_judge_config_hash_changes_with_the_rubric():
    from judge_kit.vault import config_hash

    a = J.judge_config(J.rubric_v1("A sentence."), 0)
    b = J.judge_config(J.rubric_v1("Another sentence."), 1)
    assert config_hash(a) != config_hash(b)
    assert a["model"] == "claude-sonnet-5-5" and a["yes_at"] == 50


def test_tuning_sample_caps_each_label_per_request_and_is_fixed():
    labels = _labels(n=500)
    ids = J.tuning_ids(labels, 150, seed=3)
    assert ids == J.tuning_ids(labels, 150, seed=3)
    per = pd.Series([(i.split(":")[0], labels[i]) for i in ids]).value_counts()
    assert per.max() == 150 and len(per) == 6


def test_agreement_by_request_and_selection_key():
    labels = {"206:a": True, "206:b": False, "201:c": True, "201:d": False}
    lk = {"206:a": 90, "206:b": 20, "201:c": 30, "201:d": 10}
    judged = {i: J.Judgment(likelihood=v, responsive=v >= 50) for i, v in lk.items()}
    a = J.agreement_by_request(judged, labels)
    assert a["206"]["recall"]["k"] == 1 and a["201"]["recall"]["k"] == 0
    assert a["206"]["specificity"]["rate"] == 1.0
    assert a["201"]["auc"] == 1.0  # ranked right, called wrong
    assert J.selection_key(a) == pytest.approx((1.0 + 0.5) / 2)


# ---------------------------------------------------------------- second review round


def test_append_after_a_torn_line_keeps_the_new_record(tmp_path):
    path = tmp_path / "j.jsonl"
    path.write_text(json.dumps({"key": "206:a", "likelihood": 5.0, "responsive": False}) + "\n" + '{"key": "206:b", "lik')
    J.judge_many([("206:b", "SYS", "doc b")], path, workers=1, runner=lambda a, s, c: fake_reply(result='{"likelihood": 70, "reason": "r"}'), log=lambda s: None)
    got = J.load_judgments(path)
    assert set(got) == {"206:a", "206:b"} and got["206:b"].likelihood == 70


def test_judgments_are_fsynced_as_they_land(tmp_path, monkeypatch):
    synced = []
    real = J.os.fsync
    monkeypatch.setattr(J.os, "fsync", lambda fd: (synced.append(fd), real(fd)))
    jobs = [(f"206:d{i}", "SYS", f"doc {i}") for i in range(4)]
    J.judge_many(jobs, tmp_path / "j.jsonl", workers=2, runner=lambda a, s, c: fake_reply(result='{"likelihood": 70, "reason": "r"}'), log=lambda s: None)
    assert len(synced) == 4


def test_limit_errors_stop_the_queue(tmp_path):
    sent = []

    def runner(argv, stdin, cwd):
        sent.append(stdin)
        return json.dumps({"type": "result", "subtype": "error", "is_error": True, "result": "Claude usage limit reached", "usage": {}})

    jobs = [(f"206:d{i}", "SYS", f"doc {i}") for i in range(200)]
    res, info = J.judge_many(jobs, tmp_path / "j.jsonl", workers=1, runner=runner, log=lambda s: None, abort_after_limit_errors=5)
    assert info["aborted"] and len(sent) == 5 and info["new_calls"] == 5


def test_v1_runs_reject_the_v0_reply_shape():
    reply = fake_reply(result='{"responsive": true, "confidence": 90, "reason": "r"}')
    assert J.parse_reply(reply).error == "reply_no_likelihood"
    assert J.parse_reply(reply, accept_v0=True).likelihood == 90


def test_first_pilot_format_records_are_skipped(tmp_path):
    path = tmp_path / "j.jsonl"
    path.write_text(json.dumps({"id": "206:a", "run": 1, "responsive": True}) + "\n")
    assert J.load_judgments(path) == {}


def test_selected_round_ties_go_to_the_earlier_round():
    assert J.selected_round({0: 0.6, 1: 0.7, 2: 0.7, 3: 0.65}) == 1
