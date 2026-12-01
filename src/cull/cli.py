"""Command line: python -m cull <command>. Prints counts and metrics only, never text.

Data lives under $CULL_DATA (default ~/scratch/cull-data):
  raw/                 downloads (scripts/fetch.sh), SHA256SUMS beside it
  corpus.parquet       parsed corpus (cull parse)
  coverage.json        (cull coverage)
  scores/<name>.parquet  per-document scores (docid, topic, score)
  results/<name>.json  recall@20k per topic with 95% intervals
  nist/                NIST toolkit work directory
"""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

import numpy as np
import pandas as pd

from cull import data as D
from cull import estimator as E

K = E.K_DEFAULT


def data_dir() -> Path:
    return Path(os.environ.get("CULL_DATA", Path.home() / "scratch" / "cull-data"))


def _paths() -> dict[str, Path]:
    d = data_dir()
    return {
        "dir": d,
        "raw": d / "raw",
        "qrels": d / "raw" / "qrels.t10legallearn",
        "seed": d / "raw" / "seed.csv",
        "corpus": d / "corpus.parquet",
        "results": d / "results",
        "scores": d / "scores",
        "nist": d / "nist",
    }


def _inputs(*names: str) -> dict[str, Path]:
    p = _paths()
    return {n: p[n] for n in names}


def _write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=float))


def _samples(qrels: pd.DataFrame, seed: pd.DataFrame, exclude_seeds: bool = True) -> dict[int, E.Sample]:
    out = {}
    for t in D.TOPICS:
        excl = D.seed_ids(seed, t) if exclude_seeds else frozenset()
        out[t] = E.build_sample(qrels[qrels["topic"] == t], excl)
    return out


def _corpus_id_set() -> set[str]:
    from cull.corpus_access import corpus_ids

    return set(corpus_ids(_paths()["corpus"]))


def _estimates(samples, scores_by_topic, reps=E.REPS_DEFAULT, seed=E.SEED_DEFAULT) -> list[E.Estimate]:
    return [E.bootstrap_recall(samples[t], scores_by_topic[t], k=K, reps=reps, seed=seed) for t in D.TOPICS]


def _report(name: str, ests: list[E.Estimate], extra: dict | None = None) -> dict:
    res = {"contender": name, "k": K, "topics": {e.topic: e.as_dict() for e in ests}}
    if extra:
        res.update(extra)
    _write_json(_paths()["results"] / f"{name}.json", res)
    for e in ests:
        print(f"{name:>14} topic {e.topic}: recall@20k {e.recall:.3f}  95% [{e.lo:.3f}, {e.hi:.3f}]  R_hat {e.r_hat:.0f}  n {e.n_scored}")
    return res


def _save_scores(name: str, samples, scores_by_topic) -> None:
    rows = [
        pd.DataFrame({"topic": t, "docid": samples[t].docids, "score": scores_by_topic[t]}) for t in D.TOPICS
    ]
    p = _paths()["scores"] / f"{name}.parquet"
    p.parent.mkdir(parents=True, exist_ok=True)
    pd.concat(rows).to_parquet(p, index=False)


# ---------------------------------------------------------------- commands


def cmd_parse(args) -> None:
    from cull.corpus import parse_tar

    p = _paths()
    stats = parse_tar(p["raw"] / "edrmv2txt-v2.tar.bz2", p["corpus"])
    _write_json(p["dir"] / "corpus_stats.json", stats)
    print(json.dumps(stats, indent=2))


def cmd_coverage(args) -> None:
    from cull.coverage import coverage

    p = _paths()
    qrels = D.read_qrels(p["qrels"])
    seed = D.read_seed(p["seed"])
    cov = coverage(qrels, seed, _corpus_id_set(), D.TOPICS)
    for t in D.TOPICS:
        ts = D.training_set(seed, t)
        cov["topics"][t]["training_set"] = {
            "docs": len(ts.docids),
            "relevant": sum(ts.labels),
            "rows_labelled_0_1": ts.n_rows_01,
            "duplicate_rows_collapsed": ts.n_duplicate,
            "conflicting_docs_dropped": ts.n_conflicting_docs,
        }
        q = qrels[qrels["topic"] == t]
        cov["topics"][t]["strata"] = {
            int(s): {"rows": int((g).shape[0]), "judged": int((g["label"] >= 0).sum()), "relevant": int((g["label"] == 1).sum())}
            for s, g in q.groupby("stratum")
        }
    _write_json(p["dir"] / "coverage.json", cov)
    print(json.dumps(cov, indent=2))


def cmd_fakes(args) -> None:
    from cull.track import scoring_run

    p = _paths()
    qrels = D.read_qrels(p["qrels"])
    seed = D.read_seed(p["seed"])
    samples = _samples(qrels, seed)
    for name, fn in (("fake-perfect", E.perfect_scores), ("fake-random", E.random_scores)):
        with scoring_run(name, {"contender": name, "k": K, "reps": E.REPS_DEFAULT}, _inputs("qrels", "seed")) as log:
            ests = _estimates(samples, {t: fn(samples[t]) for t in D.TOPICS})
            log(ests)
        _report(name, ests, {"expected_random": K / D.N_COLLECTION})


def cmd_bm25(args) -> None:
    """Index the whole collection, score every document for each request, then
    (1) estimate recall from the scored set, (2) send the full run through NIST's toolkit."""
    import pyarrow.parquet as pq

    from cull import nist
    from cull.contenders import bm25
    from cull.topics import REQUESTS
    from cull.track import scoring_run

    p = _paths()
    qrels = D.read_qrels(p["qrels"])
    seed = D.read_seed(p["seed"])
    samples = _samples(qrels, seed)
    samples_all = _samples(qrels, seed, exclude_seeds=False)

    from cull.nist import TOOLKIT_FILES

    inputs = {**_inputs("qrels", "seed", "corpus"), **{f: p["raw"] / f for f in TOOLKIT_FILES}}
    with scoring_run("bm25", {"contender": "bm25", "k": K, **bm25.PARAMS}, inputs) as log:
        t0 = time.time()
        docids = np.asarray(pq.read_table(p["corpus"], columns=["docid"])["docid"].to_pylist(), dtype=object)

        def stream_texts():
            for b in pq.ParquetFile(p["corpus"]).iter_batches(batch_size=10_000, columns=["text"]):
                yield from b.column(0).to_pylist()

        retriever = bm25.build_index(stream_texts())
        print(f"bm25 index built over {len(docids)} docs in {time.time() - t0:.0f}s", flush=True)
        pos = {d: i for i, d in enumerate(docids)}
        full: dict[int, np.ndarray] = {t: bm25.score_all(retriever, REQUESTS[t]) for t in D.TOPICS}

        def lookup(sample: E.Sample, t: int) -> np.ndarray:
            return np.array([full[t][pos[d]] if d in pos else -np.inf for d in sample.docids])

        sc = {t: lookup(samples[t], t) for t in D.TOPICS}
        ests = _estimates(samples, sc)
        log(ests)
        _save_scores("bm25", samples, sc)
        _report("bm25", ests, {"params": bm25.PARAMS, "missing_scored_docs": {t: int(np.isinf(sc[t]).sum()) for t in D.TOPICS}})

        # Same scores over all judged documents (no seed exclusion): the population NIST evaluates.
        sc_all = {t: lookup(samples_all[t], t) for t in D.TOPICS}
        ests_all = _estimates(samples_all, sc_all)
        log(ests_all, prefix="all_judged.")
        _report("bm25-all-judged", ests_all)

        # Full run for NIST's toolkit. qrels documents absent from the corpus go at the bottom.
        runs = {}
        for t in D.TOPICS:
            qids = qrels.loc[qrels["topic"] == t, "docid"].to_numpy(dtype=object)
            missing = np.array([d for d in qids if d not in pos], dtype=object)
            floor = float(full[t].min()) - 1.0
            runs[t] = (
                np.concatenate([docids, missing]),
                np.concatenate([full[t], np.full(len(missing), floor)]),
            )
        p["nist"].mkdir(parents=True, exist_ok=True)
        run_path = p["nist"] / "cullbm25A"
        nist.write_run(run_path, runs, "cullbm25A")
        table = nist.run_toolkit(p["raw"], p["qrels"], run_path, p["nist"])
        official = nist.parse_table(table, k=K)
        check = {}
        for e_all, e in zip(ests_all, ests, strict=True):
            t = e.topic
            check[t] = {
                "nist_recall_at_20k": official[t]["recall"],
                "nist_n_ranked": official[t]["n"],
                "nist_r_total": official[t]["r_total"],
                "ours_all_judged": e_all.as_dict(),
                "ours_seed_excluded": e.as_dict(),
                "abs_diff_all_judged": abs(official[t]["recall"] - e_all.recall),
            }
            log.metrics({f"nist.recall_at_20k.{t}": official[t]["recall"], f"nist.abs_diff_all_judged.{t}": check[t]["abs_diff_all_judged"]})
            print(f"nist-check topic {t}: NIST {official[t]['recall']:.3f}  ours(all judged) {e_all.recall:.3f} [{e_all.lo:.3f}, {e_all.hi:.3f}]  ours(seed-excluded) {e.recall:.3f}")
        _write_json(p["results"] / "nist_check.json", check)


def cmd_dense(args) -> None:
    from cull.contenders import dense
    from cull.corpus_access import text_getter
    from cull.pipeline import bottom_missing
    from cull.topics import REQUESTS
    from cull.track import scoring_run

    p = _paths()
    qrels = D.read_qrels(p["qrels"])
    seed = D.read_seed(p["seed"])
    samples = _samples(qrels, seed)
    all_ids = sorted(set().union(*[set(samples[t].docids) for t in D.TOPICS]))
    get_text = text_getter(p["corpus"], all_ids)
    model, revision = dense.load()
    params = {"contender": "dense", "k": K, **dense.PARAMS, "revision": revision}
    with scoring_run("dense", params, _inputs("qrels", "seed", "corpus")) as log:
        t0 = time.time()
        emb = dense.embed_docs(model, get_text(all_ids))
        print(f"embedded {len(all_ids)} docs in {time.time() - t0:.0f}s", flush=True)
        row = {d: i for i, d in enumerate(all_ids)}
        sc = {}
        for t in D.TOPICS:
            q = dense.embed_query(model, REQUESTS[t])
            s = dense.scores(emb[[row[d] for d in samples[t].docids]], q)
            sc[t] = bottom_missing(samples[t], s, get_text.known)
        ests = _estimates(samples, sc)
        log(ests)
    _save_scores("dense", samples, sc)
    _report("dense", ests, {"params": params})


def cmd_linear(args) -> None:
    from cull.contenders import linear
    from cull.corpus_access import text_getter
    from cull.pipeline import linear_topic
    from cull.track import scoring_run

    p = _paths()
    qrels = D.read_qrels(p["qrels"])
    seed = D.read_seed(p["seed"])
    samples = _samples(qrels, seed)
    params = {"contender": "linear", "k": K, **linear.PARAMS}
    with scoring_run("linear", params, _inputs("qrels", "seed", "corpus")) as log:
        sc = {}
        train_info = {}
        for t in D.TOPICS:
            sc[t], train_info[t] = linear_topic(seed, t, samples[t], lambda ids: text_getter(p["corpus"], ids))
        ests = _estimates(samples, sc)
        log(ests)
    _save_scores("linear", samples, sc)
    _report("linear", ests, {"params": params, "training": train_info})


def cmd_token_lengths(args) -> None:
    """Share of documents longer than the cross-encoder's 512-token window (counts only)."""
    from transformers import AutoTokenizer

    from cull import token_lengths as TL
    from cull.topics import REQUESTS

    p = _paths()
    qrels = D.read_qrels(p["qrels"])
    seed = D.read_seed(p["seed"])
    samples = _samples(qrels, seed)
    tok = AutoTokenizer.from_pretrained(TL.MODEL)
    ids, n = TL.doc_token_counts(p["corpus"], tok)
    pos = {d: i for i, d in enumerate(ids)}
    doc_over = n + 2 > TL.WINDOW
    out = {"tokenizer": TL.MODEL, "window": TL.WINDOW, "collection_doc_alone": TL.share(doc_over), "topics": {}}
    for t in D.TOPICS:
        q = len(tok(REQUESTS[t], add_special_tokens=False)["input_ids"])
        pair_over = q + n + 3 > TL.WINDOW
        sd = np.array([pos[d] for d in sorted(D.seed_ids(seed, t))])
        sc = np.array([pos[d] for d in samples[t].docids])
        out["topics"][t] = {
            "request_tokens": q,
            "collection": {"pair": TL.share(pair_over), "doc_alone": TL.share(doc_over)},
            "seed_set_all_labels": {"pair": TL.share(pair_over[sd]), "doc_alone": TL.share(doc_over[sd])},
            "scored_set": {"pair": TL.share(pair_over[sc]), "doc_alone": TL.share(doc_over[sc])},
        }
    _write_json(p["dir"] / "token_lengths.json", out)
    print(json.dumps(out, indent=2))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="cull")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn, h in (
        ("parse", cmd_parse, "corpus tar -> corpus.parquet"),
        ("coverage", cmd_coverage, "judged and seed ids resolved against the corpus"),
        ("fakes", cmd_fakes, "perfect and random fake contenders"),
        ("bm25", cmd_bm25, "BM25 over the full collection + NIST toolkit cross-check"),
        ("dense", cmd_dense, "bge-small dense vectors over the scored sets"),
        ("linear", cmd_linear, "TF-IDF logistic regression on seed labels"),
        ("token-lengths", cmd_token_lengths, "share of documents over a 512-token cross-encoder window"),
    ):
        sub.add_parser(name, help=h).set_defaults(fn=fn)
    args = ap.parse_args(argv)
    args.fn(args)
