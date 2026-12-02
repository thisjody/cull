"""Per-topic contender steps shared by the CLI and the tests."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable

import numpy as np
import pandas as pd

from cull import data as D
from cull import estimator as E
from cull.contenders import linear

# make_getter(ids) -> get_text callable with a `.known` frozenset of ids it holds.
MakeGetter = Callable[[Iterable[str]], Callable]


def bottom_missing(sample: E.Sample, scores: np.ndarray, known) -> np.ndarray:
    """Documents absent from the corpus cannot be scored: they rank last."""
    mask = np.array([d not in known for d in sample.docids], dtype=bool)
    s = np.asarray(scores, dtype=np.float64).copy()
    s[mask] = -np.inf
    return s


def linear_topic(seed: pd.DataFrame, topic: int, sample: E.Sample, make_getter: MakeGetter) -> tuple[np.ndarray, dict]:
    """Train on the topic's labelled seed documents only, then score the scored set."""
    ts = D.training_set(seed, topic)
    allowed = D.seed_ids(seed, topic)
    train_text = make_getter(ts.docids)
    keep = [i for i, d in enumerate(ts.docids) if d in train_text.known]
    ids = [ts.docids[i] for i in keep]
    labels = [ts.labels[i] for i in keep]
    model = linear.fit(ids, labels, train_text, allowed)
    test_text = make_getter(sample.docids)
    s = linear.score(model, list(sample.docids), test_text)
    info = {
        "train_docs": len(ids),
        "train_relevant": int(sum(labels)),
        "seed_docs_missing_from_corpus": len(ts.docids) - len(ids),
    }
    return bottom_missing(sample, s, test_text.known), info


def crossenc_topic(
    seed: pd.DataFrame,
    topic: int,
    scored_ids,
    make_getter: MakeGetter,
    request: str,
    tokenizer,
    model_factory: Callable[[], object],
    device: str = "cpu",
    passes_grid=None,
    train_seeds=None,
    cache_dir=None,
    log: Callable[[str], None] = print,
    fingerprint: str = "",
) -> tuple[dict[str, np.ndarray], dict]:
    """Contender 3 for one request: CV for the pass count, then the training seeds
    and the first-window variant, all on seed documents only; then score.

    Every model is trained before any scored document's text is requested.
    Returns ({run name: scores in `scored_ids` order}, info). Run names are
    "seed<N>" and "first_window". `cache_dir` keeps finished CV folds so an
    interrupted job resumes; the cache is keyed by the topic, the training
    ids and labels, the request, the window length, the training settings and
    `fingerprint` (the model revision and code sha).
    """
    import json
    from pathlib import Path

    from sklearn.metrics import roc_auc_score

    from cull import chunking
    from cull.contenders import crossenc as X

    passes_grid = tuple(passes_grid or X.PASSES_GRID)
    train_seeds = tuple(X.TRAIN_SEEDS if train_seeds is None else train_seeds)
    scored_ids = list(scored_ids)
    ts = D.training_set(seed, topic)
    allowed = D.seed_ids(seed, topic)
    X.check_ids(ts.docids, allowed, scored_ids)

    train_text = make_getter(ts.docids)
    keep = [i for i, d in enumerate(ts.docids) if d in train_text.known]
    ids = [ts.docids[i] for i in keep]
    labels = np.asarray([ts.labels[i] for i in keep])
    X.check_ids(ids, allowed)
    qlen = len(tokenizer(request, add_special_tokens=False)["input_ids"])
    length = chunking.doc_tokens_per_window(qlen)
    tw = chunking.window_docs(tokenizer, train_text(ids), length)
    enc = X.Encoded(tokenizer, request, tw)
    pad = enc.pad
    info: dict = {
        "topic": topic,
        "request_tokens": qlen,
        "window_doc_tokens": length,
        "train_docs": len(ids),
        "train_relevant": int(labels.sum()),
        "over_cap_train": chunking.over_cap_share(tw),
    }

    # 1. pass count by repeated stratified 5-fold CV, seed set only
    cache = Path(cache_dir) / X.cv_cache_key(topic, ids, labels, request, length, fingerprint) if cache_dir else None
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
        info["cv_cache_key"] = cache.name
    table = []
    splits = X.cv_splits(labels)
    t0 = time.time()
    for si, (tr, te) in enumerate(splits):
        for p in passes_grid:
            f = cache / f"cv_{topic}_{si}_{p}.json" if cache else None
            if f is not None and f.exists():
                table.append(json.loads(f.read_text()))
                continue
            m = model_factory()
            tinfo = X.train(m, enc.subset(tr), labels[tr], p, X.CV_TRAIN_SEED, enc.qlen, pad, device)
            s = X.score(m, enc.subset(te), enc.qlen, pad, device)
            row = {"split": si, "repeat": si // X.CV_SPLITS, "fold": si % X.CV_SPLITS, "passes": p, "auc": float(roc_auc_score(labels[te], s)), "train_seconds": tinfo["seconds"]}
            table.append(row)
            if f is not None:
                tmp = f.with_suffix(".tmp")
                tmp.write_text(json.dumps(row))
                tmp.replace(f)  # atomic: a killed job never leaves half a row
            log(f"cv topic {topic} split {si} passes {p}: auc {row['auc']:.4f} ({tinfo['seconds']:.0f}s)")
    choice = X.choose_passes(table)
    passes = choice["chosen"]
    info.update(cv_table=table, cv_choice=choice, cv_seconds=time.time() - t0)
    log(f"topic {topic}: passes chosen {passes} (best {choice['best']})")

    # 2. the training seeds on the full seed set, and the first-window variant
    models = {}
    train_info = {}
    all_idx = list(range(len(ids)))
    for sd in train_seeds:
        m = model_factory()
        train_info[f"seed{sd}"] = X.train(m, enc.subset(all_idx), labels, passes, sd, enc.qlen, pad, device)
        models[f"seed{sd}"] = m
        log(f"topic {topic} seed {sd}: trained ({train_info[f'seed{sd}']['seconds']:.0f}s)")
    m = model_factory()
    train_info["first_window"] = X.train(m, enc.subset(all_idx, first_only=True), labels, passes, train_seeds[0], enc.qlen, pad, device)
    models["first_window"] = m
    info["train"] = train_info

    # 3. only now read the scored documents
    test_text = make_getter(scored_ids)
    sw = chunking.window_docs(tokenizer, test_text(scored_ids), length)
    senc = X.Encoded(tokenizer, request, sw)
    info["over_cap_scored"] = chunking.over_cap_share(sw)
    missing = np.array([d not in test_text.known for d in scored_ids], dtype=bool)
    out = {}
    t1 = time.time()
    for name, m in models.items():
        s = X.score(m, senc.subset(range(len(scored_ids)), first_only=(name == "first_window")), senc.qlen, pad, device)
        s[missing] = -np.inf
        out[name] = s
    info["score_seconds"] = time.time() - t1
    return out, info
