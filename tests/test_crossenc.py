"""Contender 3: the cross-encoder loop, on a tiny offline BERT (no network, no real data).

Covers the seed-only training guard and the leakage property for this contender:
training reads text for seed ids only, and every model is trained before any
scored document's text is requested.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

torch = pytest.importorskip("torch")
transformers = pytest.importorskip("transformers")

from cull import chunking  # noqa: E402
from cull import data as D  # noqa: E402
from cull import estimator as E  # noqa: E402
from cull.contenders import crossenc as X  # noqa: E402
from cull.contenders.linear import LeakageError  # noqa: E402
from cull.pipeline import crossenc_topic  # noqa: E402

WORDS = "analyst rating stock coverage lunch golf parking weather memo the of".split()
TOPIC = 206
REQUEST = "analyst rating of the stock"


def tiny_tokenizer():
    from tokenizers import Tokenizer, models, normalizers, pre_tokenizers
    from transformers import PreTrainedTokenizerFast

    vocab = {t: i for i, t in enumerate(["[PAD]", "[UNK]", "[CLS]", "[SEP]", "[MASK]", *WORDS])}
    tk = Tokenizer(models.WordPiece(vocab, unk_token="[UNK]"))
    tk.normalizer = normalizers.BertNormalizer(lowercase=True)
    tk.pre_tokenizer = pre_tokenizers.BertPreTokenizer()
    return PreTrainedTokenizerFast(tokenizer_object=tk, unk_token="[UNK]", pad_token="[PAD]", cls_token="[CLS]", sep_token="[SEP]", mask_token="[MASK]")


def tiny_model():
    from transformers import BertConfig, BertForSequenceClassification

    torch.manual_seed(0)
    cfg = BertConfig(vocab_size=len(WORDS) + 5, hidden_size=16, num_hidden_layers=1, num_attention_heads=2, intermediate_size=32, max_position_embeddings=512, num_labels=1)
    return BertForSequenceClassification(cfg)


def _text(rng, n):
    return " ".join(rng.choice(WORDS, size=n))


def test_check_ids_guard():
    with pytest.raises(LeakageError):
        X.check_ids(["a", "b"], frozenset({"a"}))
    with pytest.raises(LeakageError):
        X.check_ids(["a"], frozenset({"a", "b"}), scored_ids=["b", "c"])
    X.check_ids(["a"], frozenset({"a", "b"}), scored_ids=["c"])


def test_score_is_max_window_logit():
    tok = tiny_tokenizer()
    rng = np.random.default_rng(0)
    texts = [_text(rng, 900), _text(rng, 5), ""]
    w = chunking.window_docs(tok, texts, 400)
    enc = X.Encoded(tok, REQUEST, w)
    assert [len(d) for d in enc.docs] == [3, 1, 1]
    m = tiny_model()
    s = X.score(m, enc.docs, enc.qlen, enc.pad, "cpu")
    per_window = X.window_logits(m, [x for d in enc.docs for x in d], enc.qlen, enc.pad, "cpu")
    assert s[0] == pytest.approx(per_window[:3].max())
    assert s[1] == pytest.approx(per_window[3])
    # the pair layout: [CLS] request [SEP] window [SEP], no window longer than 512
    assert all(len(x) <= 512 for d in enc.docs for x in d)
    assert enc.docs[2][0].tolist() == [tok.cls_token_id, *enc.q, tok.sep_token_id, tok.sep_token_id]


def test_train_schedule_counts_and_seeded():
    tok = tiny_tokenizer()
    rng = np.random.default_rng(1)
    texts = [_text(rng, int(rng.integers(5, 700))) for _ in range(37)]
    labels = np.array([1] * 7 + [0] * 30)
    enc = X.Encoded(tok, REQUEST, chunking.window_docs(tok, texts, 200))
    a, b = tiny_model(), tiny_model()
    ia = X.train(a, enc.docs, labels, 2, 5, enc.qlen, enc.pad, "cpu")
    X.train(b, enc.docs, labels, 2, 5, enc.qlen, enc.pad, "cpu")
    assert ia["steps"] == 2 * 3  # ceil(37 / 16) = 3 per pass
    assert ia["warmup_steps"] == 1  # ceil(0.1 * 6)
    assert ia["pos_weight"] == pytest.approx(30 / 7)
    for pa, pb in zip(a.parameters(), b.parameters(), strict=True):
        assert torch.equal(pa, pb)
    # training moved the weights, and another seed lands elsewhere
    start, c = tiny_model(), tiny_model()
    assert any(not torch.equal(pa, p0) for pa, p0 in zip(a.parameters(), start.parameters(), strict=True))
    X.train(c, enc.docs, labels, 2, 6, enc.qlen, enc.pad, "cpu")
    assert any(not torch.equal(pa, pc) for pa, pc in zip(a.parameters(), c.parameters(), strict=True))


def test_warmup_rises_from_zero():
    assert X.warmup_factor(0, 4) == 0.0
    assert X.warmup_factor(2, 4) == 0.5
    assert X.warmup_factor(4, 4) == 1.0
    assert X.warmup_factor(40, 4) == 1.0


def test_cv_cache_key_changes_with_inputs():
    base = dict(topic=206, ids=["a", "b"], labels=[0, 1], request="r", length=387, fingerprint="rev1")
    k = X.cv_cache_key(**base)
    assert k == X.cv_cache_key(**base)
    for change in ({"labels": [1, 0]}, {"ids": ["a", "c"]}, {"request": "s"}, {"length": 386}, {"fingerprint": "rev2"}, {"topic": 201}):
        assert X.cv_cache_key(**{**base, **change}) != k


def test_choose_passes_one_se_rule():
    rows = []
    for p, base in ((1, 0.80), (2, 0.84), (3, 0.85), (4, 0.83)):
        rows += [{"passes": p, "auc": base + d} for d in (-0.02, -0.01, 0.0, 0.01, 0.02)]
    c = X.choose_passes(rows)
    assert c["best"] == 3
    # se of p=3: std(ddof=1) of +-0.02,+-0.01,0 = 0.0158 / sqrt(5) = 0.00707; 0.84 is within it? 0.85-0.0071=0.8429 > 0.84
    assert c["chosen"] == 3
    rows = [r if r["passes"] != 2 else {**r, "auc": r["auc"] + 0.005} for r in rows]
    assert X.choose_passes(rows)["chosen"] == 2


@st.composite
def world(draw):
    n = draw(st.integers(min_value=30, max_value=45))
    docids = [f"3.{i}.X" for i in range(n)]
    strata = draw(st.lists(st.sampled_from(D.STRATA), min_size=n, max_size=n))
    qlabels = draw(st.lists(st.sampled_from(D.QREL_LABELS), min_size=n, max_size=n))
    qrels = pd.DataFrame({"topic": TOPIC, "docid": docids, "stratum": strata, "label": qlabels})
    # seed: the first 20 documents, at least 5 of each class (CV needs it), plus some -1/-2 rows
    labels = [1] * 5 + [0] * 5 + draw(st.lists(st.sampled_from(D.SEED_LABELS), min_size=10, max_size=10))
    seed = pd.DataFrame({"docid_2009": docids[:20], "topic": TOPIC, "label": labels, "docid": docids[:20]})
    other = pd.DataFrame({"docid_2009": docids[20:22], "topic": 201, "label": [0, 1], "docid": docids[20:22]})
    return qrels, pd.concat([seed, other], ignore_index=True), draw(st.integers(0, 2**16))


@settings(max_examples=8, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(world())
def test_crossenc_trains_on_seed_ids_only_and_before_scoring(w):
    qrels, seed, rs = w
    excl = D.seed_ids(seed, TOPIC)
    sample = E.build_sample(qrels, excl)
    ts = D.training_set(seed, TOPIC)
    rng = np.random.default_rng(rs)
    texts = {d: _text(rng, int(rng.integers(0, 600))) for d in qrels["docid"]}
    calls: list[list[str]] = []

    def make_getter(ids):
        held = frozenset(ids)

        def get_text(req):
            calls.append(list(req))
            return [texts[r] for r in req]

        get_text.known = held
        return get_text

    tok = tiny_tokenizer()
    trained_at: list[int] = []  # number of text requests made when each model was trained
    real_train = X.train

    def spy_train(*a, **k):
        trained_at.append(len(calls))
        return real_train(*a, **k)

    X.train = spy_train
    try:
        out, info = crossenc_topic(seed, TOPIC, list(sample.docids), make_getter, REQUEST, tok, tiny_model, passes_grid=(1,), train_seeds=(0,), log=lambda s: None)
    finally:
        X.train = real_train
    train_ids = set(ts.docids)
    # every model (25 CV folds, 1 seed, the first-window variant) trained before the scored text was requested
    assert len(trained_at) == X.CV_SPLITS * X.CV_REPEATS + 2
    assert max(trained_at) < len(calls)
    *before, last = calls
    assert before, "training text was read"
    assert {d for c in before for d in c} <= train_ids <= excl
    assert set(last) == set(sample.docids)
    assert not set(last) & excl
    assert set(out) == {"seed0", "first_window"}
    assert all(len(v) == len(sample) for v in out.values())
    assert len(info["cv_table"]) == X.CV_SPLITS * X.CV_REPEATS


def test_crossenc_topic_refuses_seed_doc_in_scored_set():
    seed = pd.DataFrame({"docid_2009": ["a", "b"], "topic": TOPIC, "label": [0, 1], "docid": ["a", "b"]})
    with pytest.raises(LeakageError):
        crossenc_topic(seed, TOPIC, ["a", "z"], lambda ids: None, REQUEST, tiny_tokenizer(), tiny_model)


def test_first_window_variant_uses_the_first_training_seed(monkeypatch):
    seen = []
    real_train = X.train

    def spy(model, docs, labels, passes, seed, *a, **k):
        seen.append(seed)
        return real_train(model, docs, labels, passes, seed, *a, **k)

    monkeypatch.setattr(X, "train", spy)
    rng = np.random.default_rng(0)
    ids = [f"d{i}" for i in range(12)]
    seed = pd.DataFrame({"docid_2009": ids, "topic": TOPIC, "label": [1] * 6 + [0] * 6, "docid": ids})
    texts = {d: _text(rng, 30) for d in [*ids, "z1"]}

    def make_getter(req):
        g = lambda r: [texts[x] for x in r]  # noqa: E731
        g.known = frozenset(req)
        return g

    crossenc_topic(seed, TOPIC, ["z1"], make_getter, REQUEST, tiny_tokenizer(), tiny_model, passes_grid=(1,), train_seeds=(3,), log=lambda s: None)
    assert seen[-2:] == [3, 3]  # the seed model, then the first-window variant


def test_run_record_written_when_the_job_fails(tmp_path, monkeypatch):
    import json

    from cull import cli
    from cull import pipeline

    work = tmp_path / "w"
    (work / "in").mkdir(parents=True)
    (work / "in" / "seed.csv").write_text("a,206,1,a\nb,206,0,b\n")
    (work / "in" / "scored_ids.json").write_text(json.dumps({"206": ["c"]}))
    monkeypatch.setenv("CULL_GIT_SHA", "abc")
    monkeypatch.setattr(X, "load", lambda rev=None: ("p", "rev", tiny_tokenizer()))

    def boom(*a, **k):
        raise RuntimeError("preempted")

    monkeypatch.setattr(pipeline, "crossenc_topic", boom)
    with pytest.raises(RuntimeError):
        cli.main(["crossenc-run", "--work", str(work), "--device", "cpu", "--topics", "206"])
    recs = [json.loads(f.read_text()) for f in (work / "out").glob("run_*.json")]
    assert len(recs) == 1
    assert recs[0]["status"] == "failed" and recs[0]["seconds"] >= 0


def test_score_max_pools_known_window_logits(monkeypatch):
    """Known logits, so the best window is not the first: max-pooling, not truncation."""
    known = np.array([1.0, 5.0, 2.0, -3.0, 0.5, 7.0])
    monkeypatch.setattr(X, "window_logits", lambda model, windows, *a, **k: known[: len(windows)])
    docs = [[np.zeros(3)] * 3, [np.zeros(3)], [np.zeros(3)] * 2]
    assert X.score(None, docs, 1, 0, "cpu").tolist() == [5.0, -3.0, 7.0]


def test_run_record_written_on_sigterm(tmp_path, monkeypatch):
    """Spot preemption arrives as SIGTERM: the attempt is still recorded."""
    import json
    import os
    import signal

    from cull import cli, pipeline

    work = tmp_path / "w"
    (work / "in").mkdir(parents=True)
    (work / "in" / "seed.csv").write_text("a,206,1,a\nb,206,0,b\n")
    (work / "in" / "scored_ids.json").write_text(json.dumps({"206": ["c"]}))
    monkeypatch.setenv("CULL_GIT_SHA", "abc")
    monkeypatch.setattr(X, "load", lambda rev=None: ("p", "rev", tiny_tokenizer()))
    monkeypatch.setattr(pipeline, "crossenc_topic", lambda *a, **k: os.kill(os.getpid(), signal.SIGTERM))
    before = signal.getsignal(signal.SIGTERM)
    with pytest.raises(SystemExit):
        cli.main(["crossenc-run", "--work", str(work), "--device", "cpu", "--topics", "206"])
    assert signal.getsignal(signal.SIGTERM) == before  # handler restored
    recs = [json.loads(f.read_text()) for f in (work / "out").glob("run_*.json")]
    assert len(recs) == 1 and recs[0]["status"] == "failed"


def test_run_refuses_without_a_code_sha(tmp_path, monkeypatch):
    """The CV cache key needs the code sha; with none known the job will not start."""
    import json

    from cull import cli, track

    work = tmp_path / "w"
    (work / "in").mkdir(parents=True)
    (work / "in" / "seed.csv").write_text("a,206,1,a\nb,206,0,b\n")
    (work / "in" / "scored_ids.json").write_text(json.dumps({"206": ["c"]}))
    monkeypatch.delenv("CULL_GIT_SHA", raising=False)
    monkeypatch.setattr(track, "git_sha", lambda: "unknown")
    monkeypatch.setattr(X, "load", lambda rev=None: ("p", "rev", tiny_tokenizer()))
    with pytest.raises(SystemExit, match="CULL_GIT_SHA"):
        cli.main(["crossenc-run", "--work", str(work), "--device", "cpu", "--topics", "206"])
    assert not list((work / "out").glob("run_*.json")) if (work / "out").exists() else True
