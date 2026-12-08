"""Contender 4: Claude reads each document and judges it against a rubric.

Route (Jody, 2026-12-02): the Claude subscription through the Claude Code CLI,
one headless `claude -p` call per document, in a fresh empty directory, with
judge-kit's lockdown flags (no tools, no MCP servers, no settings, no saved
session). `--system-prompt` replaces Claude Code's own system prompt with the
rubric, the request and (for 201) the complaint's definition; the document goes
on stdin as the user message. The model is pinned by id, and a reply reporting
any other model is an error. Effort is "low", the lowest the CLI offers; the
thinking tokens each call used are recorded when the CLI reports them.

Rubric v1 (Jody, 12/2 evening; round 0 of tuning) uses the complaint's own
wording and asks for one likelihood, 0-100, that the document is responsive:
{"likelihood": n, "reason": "..."}. Ranking runs on the likelihood; yes/no for
the agreement checks is likelihood >= 50. The step-9 pilot used the draft
(v0) format {"responsive", "confidence"}, which still parses.

A reply holds a JSON object (prose or a code fence around it is tolerated);
anything else is recorded as an error, never guessed. The reason is kept only in
the private judgments file next to the data: never printed, logged or committed,
because a model can quote a document even when told not to.

Judgments are appended to a JSON-lines file and fsynced one by one, so a run
that stops part-way keeps every finished call and resumes from the file; one bad
reply or OS error is recorded against its document and the run carries on.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import re
import statistics
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, fields
from pathlib import Path

from cull.contenders.linear import LeakageError
from cull.topics import REQUESTS

MODEL = "claude-sonnet-5-5"
EFFORT = "low"
TIMEOUT_S = 300
YES_AT = 50  # likelihood >= 50 counts as "responsive" for agreement checks

# ---------------------------------------------------------------- rubric text

# v0: the draft rubric (CLAUDE_RUBRIC.md, 2026-12-02), used by the step-9 pilot.
RUBRIC_V0 = (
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
RUBRIC = RUBRIC_V0  # kept for the pilot's record

# TREC 2009 Legal Track, Complaint J (verbatim; curly quotes as ASCII).
COMPLAINT_PARTY = 'Volteron Corporation ("Volteron" or the "Company")'
DEFINITION_DEFENDANT = (  # Definitions, paragraph 8
    'Solely for the purpose of the TREC 2009 Legal Track, the term "defendant" includes the named company above '
    "as well as all other companies or persons whose records are found in the TREC Legal Track Enron Test "
    "Collection."
)
DEFINITION_PREPAY = (  # Definitions, paragraph 10
    'Solely for the purpose of the TREC 2009 Legal Track, the term "Prepay Transactions" refers to transactions '
    "in which the Company: (i) delivers (or pays the financial equivalent of) a commodity in the future, in "
    "exchange for a single prepayment from a conduit entity or other counterparty; (ii) repays the prepayment "
    "over time, with a fixed amount of interest, through a prepaid forward contract or swap; and (iii) receives "
    "the precise amounts of commodities (or the financial equivalent) it contracted to deliver."
)
DEFINITIONS: dict[int, str] = {201: DEFINITION_PREPAY}

# The tuning lever (Jody, 12/2): the "merely shares words" sentence. Round 0 is v1 as written.
SHARES_WORDS = {
    0: "A document is not responsive merely because it shares words with the request, comes from the same "
    "people, or covers the same period.",
    # Round 1 (after round 0: recall 0.41, specificity 0.98 on the tuning sample): lean toward responsive
    # whenever the subject is touched; bare word overlap still isn't enough.
    1: "A document that touches the subject of the request at all is responsive, even if the subject comes up "
    "only in passing or in part. When in doubt, rate the likelihood higher: in a review, missing a responsive "
    "document costs more than reading an extra one. Sharing words with the request, without touching its "
    "subject, is not enough.",
    # Round 2 (after round 1: recall 0.40, specificity 0.96; leaning didn't move the line): judge by subject,
    # not vocabulary, in both directions.
    2: "Judge by subject, not by vocabulary. A document is responsive if it deals with the kind of matter the "
    "request describes even when it never uses the request's own terms: for example a deal, its structure, its "
    "accounting, its approval or the people working on it, rather than the name the request gives it. Shared "
    "words alone don't make a document responsive, and missing words alone don't make it unresponsive.",
    # Round 3 (after round 2: recall 0.53, specificity 0.95; 206 still 1/10): round 2 plus short or
    # informal communications of the kind the request names.
    3: "Judge by subject, not by vocabulary. A document is responsive if it deals with the kind of matter the "
    "request describes even when it never uses the request's own terms: for example a deal, its structure, its "
    "accounting, its approval or the people working on it, rather than the name the request gives it. A short, "
    "informal or forwarded message that reports, arranges or follows up a communication of the kind the request "
    "names counts too, even if most of it is about something else. Shared words alone don't make a document "
    "responsive, and missing words alone don't make it unresponsive.",
}


def rubric_v1(shares_words: str) -> str:
    return (
        f"You are a document reviewer in a civil litigation matter against {COMPLAINT_PARTY}. "
        f"{DEFINITION_DEFENDANT} In this collection, the Company is Enron Corp. and its subsidiaries.\n\n"
        "Decide how likely it is that the document below is responsive to the request.\n\n"
        "A document is responsive if any part of it describes, discusses, refers to, reports on or relates to the "
        "subject of the request, even briefly, even in an attachment or a forwarded message, and even if it is "
        f"routine. {shares_words}\n\n"
        "Judge only from the text. Don't guess at what other documents might say.\n\n"
        'Answer in JSON: {"likelihood": 0-100, "reason": "<one sentence, no quotes from the document>"}, where '
        "likelihood is how likely it is, from 0 to 100, that the document is responsive."
    )


def rubric_for_round(n: int) -> str:
    if n not in SHARES_WORDS:
        raise KeyError(f"no rubric written for round {n}")
    return rubric_v1(SHARES_WORDS[n])


def system_prompt(topic: int, rubric: str = RUBRIC_V0) -> str:
    s = f"{rubric}\n\nThe request:\n{REQUESTS[topic]}"
    if topic in DEFINITIONS:
        s += f"\n\nDefinition (Complaint J, paragraph 10):\n{DEFINITIONS[topic]}"
    return s


def user_prompt(text: str) -> str:
    return f"DOCUMENT:\n{text}"


# judge-kit's ClaudeCodeGrader.LOCKDOWN, pinned here so the argv is fixed even without judge-kit installed.
LOCKDOWN = ["--tools", "", "--strict-mcp-config", "--setting-sources", "", "--no-session-persistence"]


def argv(system: str, model: str = MODEL, effort: str = EFFORT) -> list[str]:
    return ["claude", "-p", "--system-prompt", system, *LOCKDOWN, "--model", model, "--effort", effort, "--output-format", "json"]


def judge_config(rubric: str, round_n: int | None = None) -> dict:
    """Everything that defines the judge, for judge-kit's freeze and for hashing."""
    return {
        "model": MODEL,
        "effort": EFFORT,
        "route": "claude -p (subscription), --system-prompt replaces Claude Code's prompt",
        "argv_flags": [*LOCKDOWN, "--model", MODEL, "--effort", EFFORT, "--output-format", "json"],
        "rubric": rubric,
        "system_prompts_sha256": {str(t): sha256(system_prompt(t, rubric)) for t in REQUESTS},
        "yes_at": YES_AT,
        "doc_cut": "16-window cap, as the cross-encoder",
        "round": round_n,
    }


def sha256(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


PARAMS = {
    "model": MODEL,
    "effort": EFFORT,
    "route": "claude -p (subscription), --system-prompt replaces Claude Code's prompt",
    "lockdown": " ".join(repr(x) for x in LOCKDOWN),
    "output_format": "json",
    "doc_on": "stdin",
    "doc_cut": "16-window cap, as the cross-encoder",
}

# ---------------------------------------------------------------- one call


@dataclass
class Judgment:
    likelihood: float | None = None  # 0-100 that the document is responsive (v1); derived for v0 replies
    responsive: bool | None = None  # likelihood >= YES_AT (v1), or the v0 reply's own answer
    confidence: float | None = None  # v0 replies only
    reason: str | None = None  # private: never printed, logged or committed
    input_tokens: int | None = None
    output_tokens: int | None = None
    thinking_tokens: int | None = None  # None when the CLI does not report it
    cache_read_tokens: int | None = None
    cache_creation_tokens: int | None = None
    prompt_tokens: int | None = None  # input + cache creation + cache read: the whole prompt the model read
    model: str | None = None
    duration_ms: float | None = None
    wall_s: float | None = None
    error: str | None = None  # a category, never reply text
    api_error_status: int | None = None


def score(responsive: bool, confidence: float) -> float:
    """v0 rank key: the model's confidence that the document is responsive."""
    return float(confidence) if responsive else 100.0 - float(confidence)


# A failed login, as the CLI and the API word it: "Invalid API key · Please run /login",
# "Not logged in", "API Error: 401 ...", an expired OAuth token, an authentication_error.
# Words, not fragments: "auth" alone or in "OAuth", never inside "author-utils".
_AUTH_PHRASES = ("invalid api key", "/login", "not logged in", "unauthorized", "forbidden",
                 "authorization failed", "failed to authenticate", "authentication failed")
_AUTH_WORDS = re.compile(r"\b(?:o?auth|authentication(?:_error)?)\b")
# The same words standing alone, never inside a path, file name or quoted identifier
# ("src/rate_limit.js", "rate_limiter.py", "(reading 'authorization')", "lib/authenticate.js").
_ALONE_L, _ALONE_R = r"(?<![/\w.'\"])", r"(?![\w./'\"])"
_AUTH_ALONE = re.compile(_ALONE_L + r"(?:authori[sz]ation|authenticate)" + _ALONE_R)
_RATE_LIMIT = re.compile(_ALONE_L + r"rate[ _]limit(?:ed|_exceeded|_error)?" + _ALONE_R)
_AUTH_STATUS = re.compile(r"(?:api error|status)[: ]+40[13]\b")  # "API Error: 401 ...", not any 401 in the text
# A limit code only as the status itself or in a status context ("API Error: 429", "status code
# 429", "HTTP 429", "Error: 529"), never inside other numbers or text ("cli.js:4291:12", "read 1529
# bytes"). "Too Many Requests" is 429's reason phrase. Also "statusCode: 429", {"status":429}, "HTTP/2 529".
_LIMIT_STATUS = re.compile(r"\b(?:error|status|status[ _]?code|code|http(?:/[\d.]+)?)[\"']?[: (=]*(429|529)\b")


def _kind(text: str, status: int | str | None = None) -> str:
    if isinstance(status, str):  # the CLI's api_error_status, should it arrive as text
        status = int(status) if status.strip().isascii() and status.strip().isdigit() else None
    if status in (401, 403):
        return "auth"
    t = text.lower()
    if "rate limit" in t or "rate_limit_error" in t or _RATE_LIMIT.search(t):
        return "rate_limit"
    for k in ("usage limit", "overloaded"):
        if k in t:
            return k.replace(" ", "_")
    if status in (429, 529):
        return str(status)
    m = _LIMIT_STATUS.search(t)
    if m:
        return m.group(1)
    if "too many requests" in t:
        return "429"
    if "timeout" in t:
        return "timeout"
    if any(k in t for k in _AUTH_PHRASES) or _AUTH_WORDS.search(t) or _AUTH_ALONE.search(t) or _AUTH_STATUS.search(t):
        return "auth"
    return "other"


def _num(x) -> float | None:
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not 0 <= x <= 100:
        return None
    return float(x)


def parse_reply(stdout: str, expected_model: str | None = MODEL, accept_v0: bool = False) -> Judgment:
    """A `claude -p --output-format json` reply -> Judgment. Errors are categories, never reply text."""
    try:
        d = json.loads(stdout)
    except (json.JSONDecodeError, TypeError):
        return Judgment(error="cli_output_not_json")
    if not isinstance(d, dict):
        return Judgment(error="cli_output_not_object")
    u = d.get("usage") if isinstance(d.get("usage"), dict) else {}
    mu = d.get("modelUsage") if isinstance(d.get("modelUsage"), dict) else {}
    details = u.get("output_tokens_details") if isinstance(u.get("output_tokens_details"), dict) else {}
    j = Judgment(
        input_tokens=u.get("input_tokens"),
        output_tokens=u.get("output_tokens"),
        thinking_tokens=details.get("thinking_tokens"),
        cache_read_tokens=u.get("cache_read_input_tokens"),
        cache_creation_tokens=u.get("cache_creation_input_tokens"),
        model=",".join(sorted(mu)) or None,
        duration_ms=d.get("duration_ms"),
        api_error_status=d.get("api_error_status"),
    )
    if isinstance(j.input_tokens, int):
        # The CLI caches the prompt, so input_tokens alone is only the uncached tail.
        j.prompt_tokens = j.input_tokens + (j.cache_read_tokens or 0) + (j.cache_creation_tokens or 0)
    if d.get("is_error") or d.get("subtype") != "success":
        status = d.get("api_error_status")
        j.error = f"cli_error:{_kind(str(d.get('result', '')) + ' ' + str(status or ''), status if isinstance(status, (int, str)) else None)}"
        return j
    if expected_model and j.model != expected_model:
        j.error = "model_mismatch"  # j.model keeps the reported id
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
    if not isinstance(obj, dict):
        j.error = "reply_not_object"
        return j
    if "likelihood" in obj:
        lk = _num(obj["likelihood"])
        if lk is None:
            j.error = "reply_likelihood_invalid"
            return j
        j.likelihood, j.responsive = lk, lk >= YES_AT
    elif not accept_v0:
        j.error = "reply_no_likelihood"
        return j
    else:
        r, c = obj.get("responsive"), _num(obj.get("confidence"))
        if not isinstance(r, bool):
            j.error = "reply_responsive_not_bool"
            return j
        if c is None:
            j.error = "reply_confidence_invalid"
            return j
        j.responsive, j.confidence, j.likelihood = r, c, score(r, c)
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
    if r.returncode != 0:
        try:
            json.loads(r.stdout)
        except (json.JSONDecodeError, TypeError):  # no JSON reply: classify what the CLI printed, on either stream
            raise RunnerError(f"exit_{r.returncode}:{_kind(r.stdout + ' ' + r.stderr)}") from None
    return r.stdout


def judge_one(system: str, text: str, runner: Runner | None = None, expected_model: str | None = MODEL, accept_v0: bool = False) -> Judgment:
    """One call. Never raises: a failure is recorded as an error category."""
    runner = runner or subprocess_runner
    t0 = time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix="cull-judge-") as cwd:
            j = parse_reply(runner(argv(system), user_prompt(text), cwd), expected_model, accept_v0)
    except RunnerError as e:
        j = Judgment(error=f"runner:{e.kind}")
    except Exception as e:  # noqa: BLE001 - one bad call must not end the run
        j = Judgment(error=f"exception:{type(e).__name__}")
    j.wall_s = time.monotonic() - t0
    return j


# ---------------------------------------------------------------- many calls, incremental and resumable

_FIELDS = {f.name for f in fields(Judgment)}
LIMIT_KINDS = ("rate_limit", "usage_limit", "429", "529", "overloaded")
# Errors that will repeat on every remaining call until someone acts: limits, and a failed login.
STOP_KINDS = (*LIMIT_KINDS, "auth")


def load_judgments(path, config_hash: str | None = None, accept_unhashed: bool = True) -> dict[str, Judgment]:
    """The latest record per key in a judgments file (a torn last line is skipped).

    With `config_hash`, only records judged under that config count; a record with no hash
    (written before records carried one) counts only with `accept_unhashed`."""
    out: dict[str, Judgment] = {}
    p = Path(path)
    if not p.exists():
        return out
    for line in p.read_text().splitlines():
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(rec, dict) or "key" not in rec:
            continue  # the first pilot run's format ({"id", "run"}) is not resumable
        h = rec.get("config_hash")
        if config_hash is not None and h != config_hash and not (h is None and accept_unhashed):
            continue  # judged under another config
        out[rec["key"]] = Judgment(**{k: v for k, v in rec.items() if k in _FIELDS})
    return out


def judge_many(
    jobs: Sequence[tuple[str, str, str]],
    path=None,
    workers: int = 4,
    runner: Runner | None = None,
    expected_model: str | None = MODEL,
    log: Callable[[str], None] = print,
    max_new: int | None = None,
    accept_v0: bool = False,
    abort_after_limit_errors: int = 8,
    config_hash: str | None = None,
    accept_unhashed: bool = True,
) -> tuple[dict[str, Judgment], dict]:
    """Judge (key, system, text) jobs, `workers` at a time.

    With `path`, every judgment is appended and fsynced as it lands, and keys that
    already have an error-free judgment there are skipped, so a rerun resumes.
    Keys whose last judgment was an error are tried again. `max_new` caps the calls
    made by this invocation. After `abort_after_limit_errors` consecutive rate-limit,
    usage-limit or authentication errors the remaining jobs are not sent
    (info["aborted"] is True), so a limit or a lapsed login never burns through the queue. With
    `config_hash`, each record carries it and only records judged under it count as done
    (see load_judgments). Returns ({key: judgment}, {"new_calls",
    "wall_s", "aborted"}).
    """
    done = load_judgments(path, config_hash, accept_unhashed) if path is not None else {}
    tag = {"config_hash": config_hash} if config_hash is not None else {}
    todo = [j for j in jobs if j[0] not in done or done[j[0]].error is not None]
    if max_new is not None:
        todo = todo[:max_new]
    lock = threading.Lock()
    fh = None
    if path is not None:
        p = Path(path)
        torn = p.exists() and p.stat().st_size > 0 and not p.read_bytes().endswith(b"\n")
        fh = open(p, "a")  # noqa: SIM115
        if torn:  # a run killed mid-line: end that line so the next record stands alone
            fh.write("\n")
    results = {k: v for k, v in done.items()}
    t0 = time.monotonic()
    count = {"n": 0, "limit_run": 0, "sent": 0}
    stop = threading.Event()

    def work(job):
        if stop.is_set():
            return
        key, system, text = job
        with lock:
            count["sent"] += 1
        j = judge_one(system, text, runner, expected_model, accept_v0)
        with lock:
            results[key] = j
            count["n"] += 1
            if j.error and any(k in j.error for k in STOP_KINDS):
                count["limit_run"] += 1
                if count["limit_run"] >= abort_after_limit_errors:
                    stop.set()
            else:
                count["limit_run"] = 0
            if fh is not None:
                fh.write(json.dumps({"key": key, **tag, **asdict(j)}) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            if count["n"] % 100 == 0:
                log(f"judged {count['n']} of {len(todo)}")

    try:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            list(ex.map(work, todo))
    finally:
        if fh is not None:
            fh.close()
    if stop.is_set():
        log(f"stopped after {abort_after_limit_errors} limit or auth errors in a row")
    return results, {"new_calls": count["sent"], "wall_s": time.monotonic() - t0, "aborted": stop.is_set()}


def cut_at_cap(tokenizer, texts: Sequence[str], length: int, max_windows: int | None = None) -> list[str]:
    """Each text cut where the cross-encoder stops reading: the end of its last window."""
    from cull import chunking

    mw = chunking.MAX_WINDOWS if max_windows is None else max_windows
    docs = chunking.window_docs(tokenizer, texts, length, mw)
    return [t[: chunking.MAX_CHARS][: d.spans[-1][1]] for t, d in zip(texts, docs, strict=True)]


# ---------------------------------------------------------------- sampling


def check_pilot(ids: Iterable[str], heldout: set[str] | frozenset[str]) -> None:
    both = set(ids) & set(heldout)
    if both:
        raise LeakageError(f"{len(both)} ids are in the sealed held-out split")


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


def tuning_ids(tune: Mapping[str, bool], per_label: int, seed: int) -> list[str]:
    """The fixed tuning sample: per request, up to `per_label` relevant and `per_label` not-relevant
    tune-split ids, seeded. The same sample is judged in every round."""
    rng = random.Random(seed)
    groups: dict[tuple[str, bool], list[str]] = {}
    for i in sorted(tune):
        groups.setdefault((i.split(":", 1)[0], bool(tune[i])), []).append(i)
    out: list[str] = []
    for g in sorted(groups):
        ids = list(groups[g])
        rng.shuffle(ids)
        out.extend(ids[:per_label])
    return sorted(out)


# ---------------------------------------------------------------- scoring a set of judgments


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


def _auc(pos: list[float], neg: list[float]) -> float | None:
    if not pos or not neg:
        return None
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def agreement_by_request(judged: Mapping[str, Judgment], labels: Mapping[str, bool]) -> dict:
    """Per request and pooled: agreement, recall (relevant caught), specificity (irrelevant
    rejected), each with a Wilson interval; the likelihood ranking's AUC; Cohen's kappa
    with judge-kit's bootstrap interval. Items without an error-free judgment are counted
    as missing, never scored."""
    from judge_kit.agreement import agreement

    out = {}
    topics = sorted({i.split(":", 1)[0] for i in labels})
    for scope in [*topics, "all"]:
        ids = [i for i in labels if scope == "all" or i.startswith(scope + ":")]
        good = [i for i in ids if i in judged and judged[i].error is None]
        tp = sum(judged[i].responsive and labels[i] for i in good)
        tn = sum((not judged[i].responsive) and (not labels[i]) for i in good)
        fp = sum(judged[i].responsive and not labels[i] for i in good)
        fn = sum((not judged[i].responsive) and labels[i] for i in good)
        rep = agreement({i: bool(judged[i].responsive) for i in good}, {i: labels[i] for i in good})
        rec, spec = _rate(tp, tp + fn), _rate(tn, tn + fp)
        out[scope] = {
            "items": len(ids), "missing": len(ids) - len(good), "tp": tp, "tn": tn, "fp": fp, "fn": fn,
            "agreement": _rate(tp + tn, len(good)), "recall": rec, "specificity": spec,
            "balanced_accuracy": ((rec["rate"] + spec["rate"]) / 2) if rec["n"] and spec["n"] else None,
            "kappa": rep.kappa, "kappa_ci": list(rep.kappa_ci),
            "auc": _auc([judged[i].likelihood for i in good if labels[i]], [judged[i].likelihood for i in good if not labels[i]]),
        }
    return out


def usage_summary(judged: Iterable[Judgment]) -> dict:
    js = list(judged)
    ok = [j for j in js if j.error is None]
    errors: dict[str, int] = {}
    for j in js:
        if j.error:
            errors[j.error] = errors.get(j.error, 0) + 1
    known = [j.thinking_tokens for j in ok if j.thinking_tokens is not None]
    return {
        "calls": len(js), "errors": sum(errors.values()), "error_kinds": errors,
        "api_error_statuses": sorted({j.api_error_status for j in js if j.api_error_status}),
        "wall_s_per_call": _stats([j.wall_s for j in js]),
        "prompt_tokens": _stats([j.prompt_tokens for j in ok]),
        "output_tokens": _stats([j.output_tokens for j in ok]),
        "thinking_tokens_total": sum(known) if known else None,
        "thinking_tokens_reported_by": len(known),
        "models_reported": sorted({j.model for j in js if j.model}),
    }


def selected_round(keys: Mapping[int, float]) -> int:
    """The pre-registered pick: the highest selection key, ties to the earlier round."""
    return max(sorted(keys), key=lambda n: (keys[n], -n))


def selection_key(summary: Mapping) -> float:
    """The rule that picks the final tuning round, fixed before round 0 ran: the mean over
    requests of each request's balanced accuracy, (recall + specificity) / 2, on the
    tuning sample. Ties go to the earlier round."""
    vals = [v["balanced_accuracy"] for k, v in summary.items() if k != "all" and v["balanced_accuracy"] is not None]
    return statistics.fmean(vals) if vals else float("-inf")


# ---------------------------------------------------------------- the pilot (plan step 9)

# The overhead baseline call: a one-character system prompt and a one-character document.
BASELINE_SYSTEM = "."
BASELINE_DOC = "."
BASELINE_TEXT_TOKENS = 5  # "." + "DOCUMENT:\n." as the model counts them, approximately (an error of a few tokens)


def run_pilot(
    texts: Mapping[str, str],
    labels: Mapping[str, bool],
    repeats: int = 2,
    workers: int = 4,
    runner: Runner | None = None,
    judgments_path=None,
    log: Callable[[str], None] = print,
    rubric: str = RUBRIC_V0,
) -> dict:
    """Judge every text `repeats` times, `workers` at a time. Returns counts and numbers only.

    `judgments_path` (optional) receives every judgment, baselines included, reasons
    included, as JSON lines; it belongs next to the data, never in logs or the repo.
    """
    jobs = [(f"baseline:{k}", BASELINE_SYSTEM, BASELINE_DOC) for k in (1, 2)]
    jobs += [(f"run{r}:{i}", system_prompt(int(i.split(":", 1)[0]), rubric), texts[i]) for r in range(1, repeats + 1) for i in sorted(texts)]
    # The baselines are not judgments of a document: no model check on them beyond the CLI's own.
    base_res, _ = judge_many(jobs[:2], judgments_path, 1, runner, expected_model=None, log=log, accept_v0=True)
    res, info = judge_many(jobs[2:], judgments_path, workers, runner, log=log, accept_v0=rubric == RUBRIC_V0)
    log(f"pilot: {info['new_calls']} calls in {info['wall_s']:.0f}s")
    base = [base_res[k] for k in ("baseline:1", "baseline:2")]
    base_in = [b.prompt_tokens for b in base if b.prompt_tokens is not None and b.error is None]
    overhead = (min(base_in) - BASELINE_TEXT_TOKENS) if base_in else None

    by = {(r, i): res[f"run{r}:{i}"] for r in range(1, repeats + 1) for i in texts}
    ok = [j for j in by.values() if j.error is None]
    use = usage_summary(by.values())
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
    quoted = sum(1 for j in ok if j.reason and ('"' in j.reason or "“" in j.reason))
    return {
        "docs": len(texts),
        "repeats": repeats,
        "workers": workers,
        **use,
        "total_wall_s": info["wall_s"],
        "baseline_calls": len(base),
        "baseline_errors": sum(b.error is not None for b in base),
        "baseline_prompt_tokens": base_in,
        "overhead_tokens": overhead,
        "token_method": "prompt tokens (input + cache creation + cache read) minus a measured overhead baseline call (no API key for count_tokens)",
        "doc_tokens": _stats(doc_tokens),
        "self_agreement": _rate(self_k, len(same)),
        "label_agreement": lab,
        "per_topic": per_topic,
        "likelihood": _stats([j.likelihood for j in ok]),
        "responsive_share_run1": _rate(sum(by[(1, i)].responsive is True for i in texts), sum(by[(1, i)].error is None for i in texts)),
        "replies_with_quote_marks": quoted,
    }


def projection(summary: dict, workers: int, full_calls: int = 12_800, lake: int = 685_592, requests: int = 3) -> dict:
    """Wall clock for the full subscription run, and the full-lake API-equivalent cost at Sonnet 5.5 prices.

    Only rubric + request + document tokens count (the CLI's overhead is subtracted).
    The pilot documents are seed documents, which run longer than the collection's,
    so the full-lake figure is a ceiling, not a lake-weighted estimate.
    """
    per_call = summary["wall_s_per_call"].get("mean")
    throughput = summary["calls"] / summary["total_wall_s"] if summary.get("total_wall_s") else None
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
            full_lake_usd_list_per_request_ceiling=per_doc_list * lake,
            full_lake_usd_batch_per_request_ceiling=per_doc_list * lake / 2,
            full_lake_usd_list_all_requests_ceiling=per_doc_list * lake * requests,
            full_lake_usd_batch_all_requests_ceiling=per_doc_list * lake * requests / 2,
            prices="Sonnet 5.5 list $2/$10 per M in/out; batch $1/$5",
        )
    return out
