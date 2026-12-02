"""Contender 4: Claude reads each document and judges it against a rubric.

Route (Jody, 2026-12-02): the Claude subscription through the Claude Code CLI,
one headless `claude -p` call per document, in a fresh empty directory, with
judge-kit's lockdown flags (no tools, no MCP servers, no settings, no saved
session). `--system-prompt` replaces Claude Code's own system prompt with the
rubric, the request and (for 201) the complaint's definition; the document goes
on stdin as the user message. The model is pinned by id; effort is "low", the
lowest the CLI offers, and the thinking tokens each call used are recorded.

The reply is JSON {"responsive": bool, "confidence": 0-100, "reason": "..."}.
Anything else is recorded as an error, never guessed. The reason is kept only in
the private judgments file next to the data: it is never printed, logged or
committed, because a model can quote a document even when told not to.

Not in this module (decisions still open with Jody): the hybrid's unsure band,
and any change to the rubric wording.
"""

from __future__ import annotations

import json
import os
import random
import statistics
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass

from cull.contenders.linear import LeakageError
from cull.topics import REQUESTS

MODEL = "claude-sonnet-5-5"
EFFORT = "low"
TIMEOUT_S = 300

# The draft rubric (CLAUDE_RUBRIC.md, 2026-12-02), as written; Markdown emphasis removed.
RUBRIC = (
    'You are a document reviewer in a civil litigation matter. "The Company" is Enron Corp. and its '
    "subsidiaries. Decide whether the document below is responsive to the request.\n\n"
    "A document is responsive if any part of it describes, discusses, refers to, reports on or relates to the "
    "subject of the request, even briefly, even in an attachment or a forwarded message, and even if it is "
    "routine. A document is not responsive merely because it shares words with the request, comes from the "
    "same people, or covers the same period.\n\n"
    "Judge only from the text. Don't guess at what other documents might say.\n\n"
    'Answer in JSON: {"responsive": true|false, "confidence": 0-100, "reason": "<one sentence, no quotes from '
    'the document>"}'
)

# TREC 2009 Legal Track, Complaint J, Definitions, paragraph 10 (verbatim; curly quotes as ASCII).
DEFINITION_PREPAY = (
    'Solely for the purpose of the TREC 2009 Legal Track, the term "Prepay Transactions" refers to transactions '
    "in which the Company: (i) delivers (or pays the financial equivalent of) a commodity in the future, in "
    "exchange for a single prepayment from a conduit entity or other counterparty; (ii) repays the prepayment "
    "over time, with a fixed amount of interest, through a prepaid forward contract or swap; and (iii) receives "
    "the precise amounts of commodities (or the financial equivalent) it contracted to deliver."
)
DEFINITIONS: dict[int, str] = {201: DEFINITION_PREPAY}

# judge-kit's ClaudeCodeGrader.LOCKDOWN, pinned here so the argv is fixed even without judge-kit installed.
LOCKDOWN = ["--tools", "", "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence"]

# The overhead baseline call: a one-character system prompt and a one-character document.
BASELINE_SYSTEM = "."
BASELINE_DOC = "."
BASELINE_TEXT_TOKENS = 5  # "." + "DOCUMENT:\n." as the model counts them, approximately (an error of a few tokens)

PARAMS = {
    "model": MODEL,
    "effort": EFFORT,
    "route": "claude -p (subscription), --system-prompt replaces Claude Code's prompt",
    "lockdown": " ".join(repr(x) for x in LOCKDOWN),
    "output_format": "json",
    "doc_on": "stdin",
    "doc_cut": "16-window cap, as the cross-encoder",
}


def system_prompt(topic: int) -> str:
    s = f"{RUBRIC}\n\nThe request:\n{REQUESTS[topic]}"
    if topic in DEFINITIONS:
        s += f"\n\nDefinition (Complaint J, paragraph 10):\n{DEFINITIONS[topic]}"
    return s


def user_prompt(text: str) -> str:
    return f"DOCUMENT:\n{text}"


def argv(system: str, model: str = MODEL, effort: str = EFFORT) -> list[str]:
    return ["claude", "-p", "--system-prompt", system, *LOCKDOWN, "--model", model, "--effort", effort, "--output-format", "json"]


def score(responsive: bool, confidence: float) -> float:
    """Rank key: the model's confidence that the document is responsive."""
    return float(confidence) if responsive else 100.0 - float(confidence)


@dataclass
class Judgment:
    responsive: bool | None = None
    confidence: float | None = None
    reason: str | None = None  # private: never printed, logged or committed
    input_tokens: int | None = None
    output_tokens: int | None = None
    thinking_tokens: int | None = None
    cache_read_tokens: int | None = None
    cache_creation_tokens: int | None = None
    prompt_tokens: int | None = None  # input + cache creation + cache read: the whole prompt the model read
    model: str | None = None
    duration_ms: float | None = None
    wall_s: float | None = None
    error: str | None = None  # a category, never reply text
    api_error_status: int | None = None


def _kind(text: str) -> str:
    t = text.lower()
    for k in ("rate limit", "usage limit", "overloaded", "429", "529", "timeout", "auth"):
        if k in t:
            return k.replace(" ", "_")
    return "other"


def parse_reply(stdout: str) -> Judgment:
    """A `claude -p --output-format json` reply -> Judgment. Errors are categories, never reply text."""
    try:
        d = json.loads(stdout)
    except (json.JSONDecodeError, TypeError):
        return Judgment(error="cli_output_not_json")
    u = d.get("usage") or {}
    mu = d.get("modelUsage") or {}
    j = Judgment(
        input_tokens=u.get("input_tokens"),
        output_tokens=u.get("output_tokens"),
        thinking_tokens=(u.get("output_tokens_details") or {}).get("thinking_tokens"),
        cache_read_tokens=u.get("cache_read_input_tokens"),
        cache_creation_tokens=u.get("cache_creation_input_tokens"),
        model=",".join(sorted(mu)) or None,
        duration_ms=d.get("duration_ms"),
        api_error_status=d.get("api_error_status"),
    )
    if j.input_tokens is not None:
        # The CLI caches the prompt, so input_tokens alone is only the uncached tail.
        j.prompt_tokens = j.input_tokens + (j.cache_read_tokens or 0) + (j.cache_creation_tokens or 0)
    if d.get("is_error") or d.get("subtype") != "success":
        j.error = f"cli_error:{_kind(str(d.get('result', '')) + ' ' + str(d.get('api_error_status', '')))}"
        return j
    text = str(d.get("result", ""))
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b < a:
        j.error = "reply_has_no_json"
        return j
    try:
        obj = json.loads(text[a : b + 1])
    except json.JSONDecodeError:
        j.error = "reply_json_unparseable"
        return j
    r, c = obj.get("responsive"), obj.get("confidence")
    if not isinstance(r, bool):
        j.error = "reply_responsive_not_bool"
        return j
    if isinstance(c, bool) or not isinstance(c, (int, float)) or not 0 <= c <= 100:
        j.error = "reply_confidence_invalid"
        return j
    j.responsive, j.confidence = r, float(c)
    reason = obj.get("reason")
    j.reason = reason if isinstance(reason, str) else None
    return j


Runner = Callable[[list[str], str, str], str]  # (argv, stdin, cwd) -> stdout


class RunnerError(RuntimeError):
    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


def subprocess_runner(argv_: list[str], stdin: str, cwd: str) -> str:
    """Run the CLI. CLAUDE_CODE_OAUTH_TOKEN comes from the environment (the subscription)."""
    cmd = [os.environ.get("CULL_CLAUDE_BIN", argv_[0]), *argv_[1:]]
    try:
        r = subprocess.run(cmd, input=stdin, capture_output=True, text=True, timeout=TIMEOUT_S, cwd=cwd)
    except subprocess.TimeoutExpired:
        raise RunnerError("timeout") from None
    if r.returncode != 0 and not r.stdout.strip():
        raise RunnerError(f"exit_{r.returncode}:{_kind(r.stderr)}")
    return r.stdout


def judge_one(system: str, text: str, runner: Runner | None = None) -> Judgment:
    runner = runner or subprocess_runner
    t0 = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="cull-judge-") as cwd:
        try:
            j = parse_reply(runner(argv(system), user_prompt(text), cwd))
        except RunnerError as e:
            j = Judgment(error=f"runner:{e.kind}")
    j.wall_s = time.monotonic() - t0
    return j


def cut_at_cap(tokenizer, texts: Sequence[str], length: int, max_windows: int | None = None) -> list[str]:
    """Each text cut where the cross-encoder stops reading: the end of its last window."""
    from cull import chunking

    mw = chunking.MAX_WINDOWS if max_windows is None else max_windows
    docs = chunking.window_docs(tokenizer, texts, length, mw)
    return [t[: chunking.MAX_CHARS][: d.spans[-1][1]] for t, d in zip(texts, docs, strict=True)]


# ---------------------------------------------------------------- the pilot (plan step 9)


def check_pilot(ids: Iterable[str], heldout: set[str] | frozenset[str]) -> None:
    both = set(ids) & set(heldout)
    if both:
        raise LeakageError(f"{len(both)} pilot ids are in the sealed held-out split")


def pilot_ids(tune: Mapping[str, bool], n: int, seed: int) -> list[str]:
    """n ids from the tune split, spread evenly over (request, label) strata. Ids are "<topic>:<docid>"."""
    rng = random.Random(seed)
    groups: dict[tuple[str, bool], list[str]] = {}
    for i in sorted(tune):
        groups.setdefault((i.split(":", 1)[0], bool(tune[i])), []).append(i)
    for g in groups.values():
        rng.shuffle(g)
    out: list[str] = []
    order = sorted(groups)
    while len(out) < n and any(groups[g] for g in order):
        for g in order:
            if groups[g] and len(out) < n:
                out.append(groups[g].pop())
    return sorted(out)


def _rate(k: int, n: int) -> dict:
    from judge_kit.agreement import wilson

    lo, hi = wilson(k, n)
    return {"k": k, "n": n, "rate": (k / n) if n else None, "lo95": lo, "hi95": hi}


def _stats(xs: list[float]) -> dict:
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return {"n": 0}
    q = lambda p: xs[min(len(xs) - 1, int(p * len(xs)))]  # noqa: E731
    return {"n": len(xs), "mean": statistics.fmean(xs), "p50": q(0.5), "p95": q(0.95), "max": xs[-1], "min": xs[0], "sum": sum(xs)}


def run_pilot(
    texts: Mapping[str, str],
    labels: Mapping[str, bool],
    repeats: int = 2,
    workers: int = 4,
    runner: Runner | None = None,
    judgments_path=None,
    log: Callable[[str], None] = print,
) -> dict:
    """Judge every text `repeats` times, `workers` at a time. Returns counts and numbers only.

    `judgments_path` (optional) receives the full judgments, reasons included, as
    JSON lines; it belongs next to the data, never in logs or the repo.
    """
    base = [judge_one(BASELINE_SYSTEM, BASELINE_DOC, runner) for _ in range(2)]
    base_in = [b.prompt_tokens for b in base if b.prompt_tokens is not None]
    overhead = (min(base_in) - BASELINE_TEXT_TOKENS) if base_in else None

    jobs = [(r, i) for r in range(1, repeats + 1) for i in sorted(texts)]
    t0 = time.monotonic()

    def work(job):
        r, i = job
        return job, judge_one(system_prompt(int(i.split(":", 1)[0])), texts[i], runner)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        results = list(ex.map(work, jobs))
    total_wall = time.monotonic() - t0
    log(f"pilot: {len(results)} calls in {total_wall:.0f}s")

    if judgments_path is not None:
        with open(judgments_path, "w") as f:
            for (r, i), j in results:
                f.write(json.dumps({"id": i, "run": r, **asdict(j)}) + "\n")

    by = {(r, i): j for (r, i), j in results}
    ok = [j for _, j in results if j.error is None]
    errors: dict[str, int] = {}
    for _, j in results:
        if j.error:
            errors[j.error] = errors.get(j.error, 0) + 1
    same = [i for i in texts if all(by[(r, i)].error is None for r in range(1, repeats + 1))]
    self_k = sum(len({by[(r, i)].responsive for r in range(1, repeats + 1)}) == 1 for i in same)
    lab = {}
    for r in range(1, repeats + 1):
        good = [i for i in texts if by[(r, i)].error is None]
        tp = sum(by[(r, i)].responsive and labels[i] for i in good)
        tn = sum((not by[(r, i)].responsive) and (not labels[i]) for i in good)
        fp = sum(by[(r, i)].responsive and not labels[i] for i in good)
        fn = sum((not by[(r, i)].responsive) and labels[i] for i in good)
        lab[f"run{r}"] = {**_rate(tp + tn, len(good)), "tp": tp, "tn": tn, "fp": fp, "fn": fn,
                          "recall": _rate(tp, tp + fn), "specificity": _rate(tn, tn + fp)}
    per_topic: dict[str, dict] = {}
    for t in sorted({i.split(":", 1)[0] for i in texts}):
        ids = [i for i in texts if i.startswith(t + ":")]
        per_topic[t] = {"docs": len(ids), "relevant": sum(labels[i] for i in ids),
                        "run1_agree": sum(by[(1, i)].error is None and by[(1, i)].responsive == labels[i] for i in ids)}
    doc_tokens = [j.prompt_tokens - overhead for j in ok if j.prompt_tokens is not None and overhead is not None]
    conf_ok = [j.confidence for j in ok]
    quoted = sum(1 for j in ok if j.reason and ('"' in j.reason or "“" in j.reason))
    return {
        "docs": len(texts),
        "repeats": repeats,
        "workers": workers,
        "calls": len(results),
        "errors": sum(errors.values()),
        "error_kinds": errors,
        "api_error_statuses": sorted({j.api_error_status for _, j in results if j.api_error_status}),
        "wall_s_per_call": _stats([j.wall_s for _, j in results]),
        "cli_duration_ms": _stats([j.duration_ms for _, j in results]),
        "total_wall_s": total_wall,
        "input_tokens_uncached": _stats([j.input_tokens for j in ok]),
        "prompt_tokens": _stats([j.prompt_tokens for j in ok]),
        "cache_creation_tokens_total": sum(j.cache_creation_tokens or 0 for j in ok),
        "output_tokens": _stats([j.output_tokens for j in ok]),
        "thinking_tokens_total": sum(j.thinking_tokens or 0 for j in ok),
        "cache_read_tokens_total": sum(j.cache_read_tokens or 0 for j in ok),
        "models_reported": sorted({j.model for j in ok if j.model}),
        "baseline_input_tokens": base_in,
        "overhead_tokens": overhead,
        "token_method": "prompt tokens (input + cache creation + cache read) minus a measured overhead baseline call (no API key for count_tokens)",
        "doc_tokens": _stats(doc_tokens),
        "self_agreement": _rate(self_k, len(same)),
        "label_agreement": lab,
        "per_topic": per_topic,
        "confidence": _stats(conf_ok),
        "responsive_share_run1": _rate(sum(by[(1, i)].responsive is True for i in texts), sum(by[(1, i)].error is None for i in texts)),
        "replies_with_quote_marks": quoted,
    }


def projection(summary: dict, workers: int, full_calls: int = 12_800, lake: int = 685_592, requests: int = 3) -> dict:
    """Wall clock for the full subscription run, and the full-lake API-equivalent cost at Sonnet 5.5 prices.

    Only rubric + request + document tokens count (the CLI's overhead is subtracted).
    """
    per_call = summary["wall_s_per_call"].get("mean")
    throughput = summary["calls"] / summary["total_wall_s"] if summary["total_wall_s"] else None
    din = summary["doc_tokens"].get("mean")
    dout = summary["output_tokens"].get("mean")
    out = {
        "full_calls": full_calls,
        "hours_at_measured_throughput": (full_calls / throughput / 3600) if throughput else None,
        "hours_from_mean_call_and_workers": (full_calls * per_call / workers / 3600) if per_call else None,
    }
    if din is not None and dout is not None:
        per_doc_list = din * 2 / 1e6 + dout * 10 / 1e6
        out.update(
            tokens_in_per_doc=din,
            tokens_out_per_doc=dout,
            usd_per_doc_list=per_doc_list,
            full_lake_usd_list_per_request=per_doc_list * lake,
            full_lake_usd_batch_per_request=per_doc_list * lake / 2,
            full_lake_usd_list_all_requests=per_doc_list * lake * requests,
            full_lake_usd_batch_all_requests=per_doc_list * lake * requests / 2,
            prices="Sonnet 5.5 list $2/$10 per M in/out; batch $1/$5",
        )
    return out
