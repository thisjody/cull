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


# ---------------------------------------------------------------- Amendment 1 and changes B, C


def _load_scores(name: str, samples) -> dict[int, np.ndarray] | None:
    """Saved scores for a contender, in each sample's docid order (None if not run)."""
    path = _paths()["scores"] / f"{name}.parquet"
    if not path.exists():
        return None
    df = pd.read_parquet(path)
    out = {}
    for t in D.TOPICS:
        d = df[df["topic"] == t].set_index("docid")["score"]
        if set(d.index) != set(samples[t].docids):
            raise ValueError(f"{name}: saved scores do not cover topic {t}'s scored set")
        out[t] = d.loc[list(samples[t].docids)].to_numpy(dtype=np.float64)
    return out


CROSSENC_SEEDS = tuple(f"crossenc-seed{i}" for i in range(5))
SINGLE = ("bm25", "dense", "dense-chunked", "linear", *CROSSENC_SEEDS, "crossenc-first")
PAIRS = (
    ("dense", "bm25", "H4 (pre-registered reading: truncated dense)"),
    ("dense-chunked", "bm25", "H4 (post-hoc: chunked dense)"),
    ("dense-chunked", "dense", "chunking, dense"),
    ("linear", "bm25", ""),
    ("linear", "dense", ""),
    ("crossenc-mean", "linear", "H1"),
    ("crossenc-mean", "bm25", ""),
    ("crossenc-first", "linear", "first-window variant"),
    ("crossenc-mean", "crossenc-first", "chunking, PyTorch"),
    *((s, "linear", "per seed") for s in CROSSENC_SEEDS),
    *((s, "bm25", "per seed") for s in CROSSENC_SEEDS),
)


def cmd_compare(args) -> None:
    """Amendment 1: single estimates, paired differences, the bulk what-if row, and
    the H1 / H4 readings, from saved scores (counts and numbers only)."""
    from cull.track import scoring_run

    p = _paths()
    qrels = D.read_qrels(p["qrels"])
    seed = D.read_seed(p["seed"])
    samples = _samples(qrels, seed)
    sc = {n: v for n in SINGLE if (v := _load_scores(n, samples)) is not None}
    seeds_run = [n for n in CROSSENC_SEEDS if n in sc]
    runs = {n: {t: v[t][None, :] for t in D.TOPICS} for n, v in sc.items()}
    if seeds_run:
        runs["crossenc-mean"] = {t: np.stack([sc[n][t] for n in seeds_run]) for t in D.TOPICS}
    out: dict = {"k": K, "contenders": sorted(runs), "single": {}, "seed_spread": {}, "paired": {}, "what_if": {}, "verdicts": {}}
    score_inputs = {f"scores.{n}": p["scores"] / f"{n}.parquet" for n in sc}
    params = {"contender": "compare", "k": K, "rule": "paired difference, Amendment 1", "contenders": ",".join(sorted(runs)), "crossenc_seeds_scored": len(seeds_run)}
    with scoring_run("compare-paired", params, {**_inputs("qrels", "seed"), **score_inputs}) as log:
        for n in sc:
            ests = _estimates(samples, sc[n])
            out["single"][n] = {e.topic: e.as_dict() for e in ests}
            log(ests, prefix=f"{n}.")
        if seeds_run:
            for t in D.TOPICS:
                r = np.array([out["single"][n][t]["recall"] for n in seeds_run])
                out["seed_spread"][t] = {"seeds": len(r), "mean": float(r.mean()), "std": float(r.std(ddof=1)) if len(r) > 1 else 0.0, "min": float(r.min()), "max": float(r.max())}
                log.metrics({f"crossenc-mean.recall_at_20k.{t}": r.mean(), f"crossenc-mean.seed_std.{t}": out["seed_spread"][t]["std"]})
        for a, b, note in PAIRS:
            if a not in runs or b not in runs:
                continue
            key = f"{a} - {b}"
            out["paired"][key] = {"note": note, "topics": {}}
            for t in D.TOPICS:
                pr = E.paired_difference(samples[t], runs[a][t], runs[b][t], k=K)
                out["paired"][key]["topics"][t] = pr.as_dict()
                log.metrics({f"paired.{a}.minus.{b}.{t}": pr.diff, f"paired.{a}.minus.{b}.{t}.lo95": pr.lo, f"paired.{a}.minus.{b}.{t}.hi95": pr.hi})
                print(f"{key:>32} topic {t}: {pr.diff:+.3f}  95% [{pr.lo:+.3f}, {pr.hi:+.3f}]  -> {pr.verdict}")
        for n, v in runs.items():
            out["what_if"][n] = {}
            for t in D.TOPICS:
                wi = [E.bulk_what_if(samples[t], r, k=K) for r in v[t]]
                row = dict(wi[0])
                if len(wi) > 1:
                    row["recall"] = float(np.mean([x["recall"] for x in wi]))
                    row["recall_as_estimated"] = float(np.mean([x["recall_as_estimated"] for x in wi]))
                    row["bulk_share_in_top_k"] = float(np.mean([x["bulk_share_in_top_k"] for x in wi]))
                out["what_if"][n][t] = row
                log.metrics({f"what_if.{n}.{t}": row["recall"]})
        # Pre-registered readings (PREREGISTRATION.md, Amendment 1 (i)).
        def beats(key):
            return [t for t in D.TOPICS if out["paired"].get(key, {}).get("topics", {}).get(t, {}).get("verdict") == "A"]

        if "crossenc-mean - linear" in out["paired"]:
            if len(seeds_run) == len(CROSSENC_SEEDS):
                w = beats("crossenc-mean - linear")
                out["verdicts"]["H1"] = {"pytorch_beats_linear_on": w, "holds": len(w) <= 1, "seeds": len(seeds_run)}
            else:  # H1 is pre-registered on the mean of all 5 seeds
                out["verdicts"]["H1_not_read"] = {"seeds_scored": len(seeds_run), "seeds_required": len(CROSSENC_SEEDS)}
        for key, label in (("dense - bm25", "H4_truncated_preregistered"), ("dense-chunked - bm25", "H4_chunked_posthoc")):
            if key in out["paired"]:
                w = beats(key)
                out["verdicts"][label] = {"dense_beats_bm25_on": w, "holds": len(w) <= 1}
    _write_json(p["results"] / "compare.json", out)
    print(json.dumps(out["verdicts"], indent=2))


def _structures(qrels: pd.DataFrame):
    from cull.coverage_sim import Structure

    out = {}
    for t in D.TOPICS:
        q = qrels[qrels["topic"] == t]
        g = q.groupby("stratum")["label"]
        out[t] = Structure(
            topic=t,
            rows={int(s): int(v.size) for s, v in g},
            judged={int(s): int((v >= 0).sum()) for s, v in g},
            relevant={int(s): int((v == 1).sum()) for s, v in g},
        )
    return out


def _sim_cell(args):
    from cull.coverage_sim import simulate

    st, label, rate, sims = args
    r = simulate(st, rate, sims=sims)
    r["bulk_rate_label"] = label
    return r


def cmd_coverage_sim(args) -> None:
    """Amendment 1 (iii): coverage of the 95% intervals on simulated lakes."""
    from concurrent.futures import ProcessPoolExecutor

    from cull import coverage_sim as C
    from cull.track import scoring_run

    p = _paths()
    qrels = D.read_qrels(p["qrels"])
    structs = _structures(qrels)
    cells = [(structs[t], label, rate, args.sims) for t in D.TOPICS for label, rate in structs[t].bulk_rates().items()]
    params = {"contender": "coverage-sim", "k": K, "sims": args.sims, "seed": C.SEED_DEFAULT, "signal": C.SIGNAL, "bonus_2010": str(C.BONUS_2010)}
    with scoring_run("coverage-sim", params, _inputs("qrels")) as log:
        with ProcessPoolExecutor(max_workers=min(len(cells), os.cpu_count() or 1)) as ex:
            res = list(ex.map(_sim_cell, cells))
        for r in res:
            for name, v in r["coverage"].items():
                log.metrics({f"coverage.{r['topic']}.{r['bulk_rate_label']}.{name}": v})
            print(f"coverage topic {r['topic']} bulk {r['bulk_rate_label']:>10} ({r['bulk_rate']:.5f}): " + "  ".join(f"{k} {v:.3f}" for k, v in r["coverage"].items()) + f"  (sims {r['sims_used']})")
    _write_json(p["results"] / "coverage_sim.json", {"params": params, "cells": res})


def cmd_dense_chunked(args) -> None:
    """Change B, post-hoc: dense rerun scored by each document's best window."""
    from cull import chunking
    from cull.contenders import crossenc, dense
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
    _, tok_rev, tok = crossenc.load()
    params = {"contender": "dense-chunked", "k": K, **dense.CHUNKED_PARAMS, **{f"chunk_{k}": v for k, v in chunking.PARAMS.items()}, "revision": revision, "window_tokenizer_revision": tok_rev, "posthoc": "change made after the first H4 result"}
    sc, caps = {}, {}
    with scoring_run("dense-chunked", params, _inputs("qrels", "seed", "corpus")) as log:
        for t in D.TOPICS:
            t0 = time.time()
            ids = list(samples[t].docids)
            texts = [x[: chunking.MAX_CHARS] for x in get_text(ids)]
            qlen = len(tok(REQUESTS[t], add_special_tokens=False)["input_ids"])
            wins = chunking.window_docs(tok, texts, chunking.doc_tokens_per_window(qlen))
            caps[t] = chunking.over_cap_share(wins)
            spans = [texts[i][a:b] for i, d in enumerate(wins) for (a, b) in d.spans]
            owner = np.repeat(np.arange(len(ids)), [len(d.spans) for d in wins])
            emb = dense.embed_texts(model, spans)
            s = dense.max_window_scores(emb, owner, len(ids), dense.embed_query(model, REQUESTS[t]))
            sc[t] = bottom_missing(samples[t], s, get_text.known)
            log.metrics({f"windows.{t}": len(spans), f"over_cap_pct.{t}": caps[t]["pct"]})
            print(f"dense-chunked topic {t}: {len(spans)} windows, over cap {caps[t]['over_cap']}/{caps[t]['docs']}, {time.time() - t0:.0f}s", flush=True)
        ests = _estimates(samples, sc)
        log(ests)
    _save_scores("dense-chunked", samples, sc)
    _report("dense-chunked", ests, {"params": params, "over_cap_scored": caps})


def cmd_crossenc_prep(args) -> None:
    """Write the cross-encoder job's inputs: the 3 topics' seed rows, the scored ids,
    and the text of exactly those documents (for a private bucket or lid)."""
    from cull.corpus_access import load_texts
    from cull.track import git_sha, sha256_file

    p = _paths()
    work = Path(args.work)
    (work / "in").mkdir(parents=True, exist_ok=True)
    qrels = D.read_qrels(p["qrels"])
    seed = D.read_seed(p["seed"])
    samples = _samples(qrels, seed)
    seed.to_csv(work / "in" / "seed.csv", header=False, index=False)
    scored = {t: list(samples[t].docids) for t in D.TOPICS}
    _write_json(work / "in" / "scored_ids.json", scored)
    need = set().union(*map(set, scored.values()), *(set(D.training_set(seed, t).docids) for t in D.TOPICS))
    texts = load_texts(p["corpus"], need)
    pd.DataFrame({"docid": list(texts), "text": list(texts.values())}).to_parquet(work / "in" / "texts.parquet", index=False)
    manifest = {"git_sha": git_sha(), "docs": len(texts), **{f"sha256.{f}": sha256_file(work / "in" / f) for f in ("seed.csv", "scored_ids.json", "texts.parquet")}}
    _write_json(work / "in" / "manifest.json", manifest)
    print(json.dumps(manifest, indent=2))


def cmd_crossenc_run(args) -> None:
    """Contender 3 on the prepared inputs (lid's CPU or a GPU job). Resumable."""
    import torch

    from cull.contenders import crossenc
    from cull.corpus_access import text_getter
    from cull.pipeline import crossenc_topic
    from cull.topics import REQUESTS

    work = Path(args.work)
    out = work / "out"
    out.mkdir(parents=True, exist_ok=True)
    device = args.device or ("cuda" if torch.cuda.is_available() else "cpu")
    if device.startswith("cuda"):
        torch.backends.cuda.matmul.allow_tf32 = True
        torch.backends.cudnn.allow_tf32 = True
    seed = D.read_seed(work / "in" / "seed.csv")
    scored = {int(k): v for k, v in json.loads((work / "in" / "scored_ids.json").read_text()).items()}
    path, rev, tok = crossenc.load(args.revision)
    if args.revision and rev != args.revision:
        raise RuntimeError("model revision mismatch")
    from cull.track import git_sha

    sha = git_sha()
    if sha == "unknown":
        raise SystemExit("crossenc-run needs the code sha (set CULL_GIT_SHA): it keys the CV cache")
    t_start = time.time()
    fingerprint = f"{rev}:{sha}"
    run = {"status": "failed", "device": device, "device_name": torch.cuda.get_device_name(0) if device.startswith("cuda") else "cpu", "torch": torch.__version__, "revision": rev, "tf32": device.startswith("cuda"), "start": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    run["topics"] = args.topics

    def on_sigterm(signum, frame):  # spot preemption: unwind so the record below is written
        raise SystemExit(128 + signum)

    import signal

    prev_handler = signal.signal(signal.SIGTERM, on_sigterm)
    try:
        for t in [int(x) for x in args.topics.split(",")]:
            fs = out / f"scores_{t}.parquet"
            if fs.exists():
                print(f"topic {t}: done already", flush=True)
                continue
            res, info = crossenc_topic(
                seed, t, scored[t], lambda ids: text_getter(work / "in" / "texts.parquet", ids), REQUESTS[t], tok,
                lambda: crossenc.new_model(path, device), device=device, cache_dir=work / "cache", log=lambda s: print(s, flush=True),
                fingerprint=fingerprint,
            )
            _write_json(out / f"info_{t}.json", info)
            tmp = out / f"scores_{t}.parquet.tmp"
            pd.DataFrame({"docid": scored[t], **res}).to_parquet(tmp, index=False)
            tmp.replace(fs)  # atomic: a partial file is never taken as done
            print(f"topic {t}: scored {len(scored[t])}", flush=True)
        run["status"] = "ok"
    finally:
        # One record per invocation, written even when the job fails, so every
        # attempt's time is counted; separate files let per-topic jobs run at once.
        signal.signal(signal.SIGTERM, prev_handler)
        run["seconds"] = time.time() - t_start
        run["end"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        _write_json(out / f"run_{args.topics.replace(',', '_')}_{int(t_start)}.json", run)


def cmd_crossenc_report(args) -> None:
    """Estimates for contender 3 from a finished job, logged to MLflow."""
    from cull import chunking
    from cull.contenders import crossenc
    from cull.track import scoring_run, sha256_file

    p = _paths()
    work = Path(args.work)
    qrels = D.read_qrels(p["qrels"])
    seed = D.read_seed(p["seed"])
    samples = _samples(qrels, seed)
    runs = [json.loads(f.read_text()) for f in sorted((work / "out").glob("run_*.json"))]
    if not runs:
        raise FileNotFoundError("no finished job records in out/")
    train_wall = sum(r["seconds"] for r in runs)
    inputs = {**_inputs("qrels", "seed", "corpus"), "job_seed": work / "in" / "seed.csv", "job_scored_ids": work / "in" / "scored_ids.json"}
    if (work / "in" / "texts.parquet").exists():
        inputs["job_texts"] = work / "in" / "texts.parquet"
    for t in D.TOPICS:
        inputs[f"job_scores_{t}"] = work / "out" / f"scores_{t}.parquet"
        inputs[f"job_info_{t}"] = work / "out" / f"info_{t}.json"

    def every(key):  # each setting across all job records, so mixed jobs show
        return ",".join(sorted({str(r[key]) for r in runs}))

    params = {"contender": "crossenc", "k": K, **crossenc.PARAMS, **{f"chunk_{k}": v for k, v in chunking.PARAMS.items()}, "revision": every("revision"), "device": every("device_name"), "torch": every("torch"), "tf32": every("tf32"), "job_attempts": len(runs), "job_failed_attempts": sum(r.get("status") != "ok" for r in runs), "job_usd_per_hour": args.usd_per_hour}
    infos, by_run = {}, {}
    with scoring_run("crossenc", params, inputs) as log:
        for t in D.TOPICS:
            df = pd.read_parquet(work / "out" / f"scores_{t}.parquet")
            if list(df["docid"]) != list(samples[t].docids):
                raise ValueError(f"topic {t}: job scored ids differ from the scored set")
            infos[t] = json.loads((work / "out" / f"info_{t}.json").read_text())
            for col in df.columns:
                if col != "docid":
                    by_run.setdefault(col, {})[t] = df[col].to_numpy(dtype=np.float64)
            ch = infos[t]["cv_choice"]
            log.metrics({f"cv.{t}.passes_chosen": ch["chosen"], f"cv.{t}.passes_best": ch["best"], f"over_cap_pct.scored.{t}": infos[t]["over_cap_scored"]["pct"], f"over_cap_pct.train.{t}": infos[t]["over_cap_train"]["pct"]})
            for pc, v in ch["summary"].items():
                log.metrics({f"cv.{t}.p{pc}.mean_auc": v["mean"], f"cv.{t}.p{pc}.se": v["se"]})
        import mlflow

        mlflow.log_dict({str(t): {"cv_table": infos[t]["cv_table"], "cv_choice": infos[t]["cv_choice"], "train": infos[t]["train"]} for t in D.TOPICS}, "crossenc_cv_and_training.json")
        mlflow.set_tag("sha256.job_manifest", sha256_file(work / "in" / "manifest.json"))
        log.metrics({"train_wall_seconds": train_wall, "train_compute_usd_est": train_wall / 3600 * args.usd_per_hour})
        results = {}
        for name, v in by_run.items():
            cname = "crossenc-first" if name == "first_window" else f"crossenc-{name}"
            ests = _estimates(samples, v)
            log(ests, prefix=f"{cname}.")
            _save_scores(cname, samples, v)
            results[cname] = {e.topic: e.as_dict() for e in ests}
            for e in ests:
                print(f"{cname:>16} topic {e.topic}: recall@20k {e.recall:.3f}  95% [{e.lo:.3f}, {e.hi:.3f}]")
    _write_json(p["results"] / "crossenc.json", {"params": params, "results": results, "jobs": runs, "train_wall_seconds": train_wall, "info": {t: {k: v for k, v in infos[t].items() if k != "cv_table"} for t in D.TOPICS}})


def cmd_crossenc_time(args) -> None:
    """Measure seconds per window (forward + backward, and forward only) on this
    machine, then estimate the whole of change C from the real window counts."""
    import torch

    from cull import chunking
    from cull.contenders import crossenc
    from cull.corpus_access import text_getter
    from cull.topics import REQUESTS

    p = _paths()
    qrels = D.read_qrels(p["qrels"])
    seed = D.read_seed(p["seed"])
    samples = _samples(qrels, seed)
    path, rev, tok = crossenc.load()
    device = "cpu"
    m = crossenc.new_model(path, device)
    full = [np.full(512, tok.sep_token_id, dtype=np.int64) for _ in range(16)]
    opt = torch.optim.AdamW(m.parameters(), lr=2e-5)
    m.train()
    t0 = time.time()
    for _ in range(args.steps):
        x = crossenc.collate(full, 10, 0, device)
        loss = m(**x).logits.sum()
        opt.zero_grad()
        loss.backward()
        opt.step()
    fb = (time.time() - t0) / (args.steps * 16)
    t0 = time.time()
    for _ in range(args.steps):
        crossenc.window_logits(m, full * 4, 10, 0, device)
    fw = (time.time() - t0) / (args.steps * 64)
    est = {"revision": rev, "threads": torch.get_num_threads(), "sec_per_window_fwd_bwd": fb, "sec_per_window_fwd": fw, "topics": {}}
    total = 0.0
    for t in D.TOPICS:
        qlen = len(tok(REQUESTS[t], add_special_tokens=False)["input_ids"])
        L = chunking.doc_tokens_per_window(qlen)
        ts = D.training_set(seed, t)
        g = text_getter(p["corpus"], list(ts.docids) + list(samples[t].docids))
        tw = chunking.window_docs(tok, g(list(ts.docids)), L)
        sw = chunking.window_docs(tok, g(list(samples[t].docids)), L)
        n = len(tw)
        w_multi = sum(len(d.ids) for d in tw if len(d.ids) > 1)
        w_train = sum(len(d.ids) for d in tw)
        w_scored = sum(len(d.ids) for d in sw)
        per_pass = w_multi * fw + n * fb  # selection pass + one window fwd/bwd per document
        cv = crossenc.CV_SPLITS * crossenc.CV_REPEATS * (sum(crossenc.PASSES_GRID) * 0.8 * per_pass + len(crossenc.PASSES_GRID) * 0.2 * w_train * fw)
        final = (len(crossenc.TRAIN_SEEDS) * max(crossenc.PASSES_GRID) * per_pass) + max(crossenc.PASSES_GRID) * n * fb + (len(crossenc.TRAIN_SEEDS) * w_scored + len(sw)) * fw
        est["topics"][t] = {"train_docs": n, "train_windows": w_train, "scored_docs": len(sw), "scored_windows": w_scored, "over_cap_train": chunking.over_cap_share(tw), "over_cap_scored": chunking.over_cap_share(sw), "cv_hours": cv / 3600, "final_hours_at_4_passes": final / 3600}
        total += cv + final
    est["total_hours_upper"] = total / 3600
    _write_json(p["dir"] / "crossenc_time.json", est)
    print(json.dumps(est, indent=2))


def _seal_vaults(seed_df: pd.DataFrame, root: Path) -> dict:
    """judge-kit: per request, split the 0/1 seed documents into tune and held-out
    (40% held out, seed 1, stratified by label) and seal the held-out ids by hash
    before any prompt runs. Re-running checks the sealed split instead of resealing."""
    from judge_kit import Vault, split

    out = {}
    for t in D.TOPICS:
        ts = D.training_set(seed_df, t)
        labels = {f"{t}:{d}": bool(lab) for d, lab in zip(ts.docids, ts.labels, strict=True)}
        sp = split(labels, heldout_frac=0.4, seed=1)
        v = Vault(root / f"vault-{t}")
        try:
            g = v.current()
            if g.manifest_hash != sp.manifest_hash():
                raise SystemExit(f"vault-{t}: the sealed held-out set is not this split")
        except Exception as e:  # nothing sealed yet
            if isinstance(e, SystemExit):
                raise
            v.seal(sp, labels)
            g = v.current()
        out[t] = {"vault": v, "manifest_hash": g.manifest_hash, "tune": v.tune_set(), "heldout": set(v.heldout_ids())}
    return out


def cmd_claude_pilot(args) -> None:
    """Plan step 9: Claude on 50 tune-split seed documents, each judged twice. Counts only."""
    import hashlib
    import subprocess

    from cull import chunking
    from cull.topics import REQUESTS

    from cull.contenders import claude_judge as J
    from cull.contenders import crossenc
    from cull.corpus_access import text_getter
    from cull.track import scoring_run, sha256_file

    p = _paths()
    seed = D.read_seed(p["seed"])
    jroot = p["dir"] / "judge"
    jroot.mkdir(parents=True, exist_ok=True)
    vaults = _seal_vaults(seed, jroot)
    tune = {i: lab for t in D.TOPICS for i, lab in vaults[t]["tune"].items()}
    heldout = set().union(*(vaults[t]["heldout"] for t in D.TOPICS))
    ids = J.pilot_ids(tune, args.n, seed=args.seed)
    J.check_pilot(ids, heldout)

    _, tok_rev, tok = crossenc.load()
    get = text_getter(p["corpus"], [i.split(":", 1)[1] for i in ids])
    texts = {}
    for t in D.TOPICS:
        tid = [i for i in ids if i.startswith(f"{t}:")]
        qlen = len(tok(REQUESTS[t], add_special_tokens=False)["input_ids"])
        cut = J.cut_at_cap(tok, get([i.split(":", 1)[1] for i in tid]), chunking.doc_tokens_per_window(qlen))
        texts.update(zip(tid, cut, strict=True))
    labels = {i: tune[i] for i in ids}
    cli_version = subprocess.run([os.environ.get("CULL_CLAUDE_BIN", "claude"), "--version"], capture_output=True, text=True).stdout.strip()
    params = {"contender": "claude-pilot", **J.PARAMS, "n_docs": len(ids), "repeats": args.repeats, "workers": args.workers,
              "pilot_seed": args.seed, "split": "judge-kit split(heldout_frac=0.4, seed=1) per request", "claude_cli": cli_version,
              "window_tokenizer_revision": tok_rev, "rubric_sha256": hashlib.sha256(J.RUBRIC.encode()).hexdigest()}
    with scoring_run("claude-pilot", params, _inputs("seed", "corpus")) as log:
        import mlflow

        for t in D.TOPICS:
            mlflow.set_tag(f"vault_manifest.{t}", vaults[t]["manifest_hash"])
            mlflow.set_tag(f"system_prompt_sha256.{t}", hashlib.sha256(J.system_prompt(t).encode()).hexdigest())
        summary = J.run_pilot(texts, labels, repeats=args.repeats, workers=args.workers, judgments_path=jroot / "pilot_judgments.jsonl")
        proj = J.projection(summary, args.workers)
        mlflow.log_dict({"pilot_ids": ids, "sealed_heldout_counts": {t: len(vaults[t]["heldout"]) for t in D.TOPICS}}, "claude_pilot_ids.json")
        mlflow.log_dict({"summary": summary, "projection": proj}, "claude_pilot_summary.json")
        flat = {
            "calls": summary["calls"], "errors": summary["errors"], "total_wall_s": summary["total_wall_s"],
            "wall_s_per_call_mean": summary["wall_s_per_call"].get("mean", 0), "wall_s_per_call_p95": summary["wall_s_per_call"].get("p95", 0),
            "prompt_tokens_mean": summary["prompt_tokens"].get("mean", 0), "output_tokens_mean": summary["output_tokens"].get("mean", 0),
            "doc_tokens_mean": summary["doc_tokens"].get("mean", 0), "overhead_tokens": summary["overhead_tokens"] or 0,
            "thinking_tokens_total": summary["thinking_tokens_total"], "self_agreement": summary["self_agreement"]["rate"] or 0,
            **{f"label_agreement.{r}": v["rate"] or 0 for r, v in summary["label_agreement"].items()},
            **{f"projection.{k}": v for k, v in proj.items() if isinstance(v, (int, float)) and v is not None},
        }
        log.metrics(flat)
    _write_json(p["results"] / "claude_pilot.json", {"params": params, "summary": summary, "projection": proj,
                                                      "judgments_sha256": sha256_file(jroot / "pilot_judgments.jsonl")})
    print(json.dumps({"summary": summary, "projection": proj}, indent=2, default=float))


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
        ("compare", cmd_compare, "Amendment 1: paired differences, bulk what-if, H1/H4 readings"),
        ("dense-chunked", cmd_dense_chunked, "dense rerun, best window (post-hoc)"),
    ):
        sub.add_parser(name, help=h).set_defaults(fn=fn)
    cs = sub.add_parser("coverage-sim", help="Amendment 1: interval coverage on simulated lakes")
    cs.add_argument("--sims", type=int, default=500)
    cs.set_defaults(fn=cmd_coverage_sim)
    cp = sub.add_parser("claude-pilot", help="plan step 9: Claude on 50 tune-split seed documents, twice")
    cp.add_argument("--n", type=int, default=50)
    cp.add_argument("--repeats", type=int, default=2)
    cp.add_argument("--workers", type=int, default=4)
    cp.add_argument("--seed", type=int, default=20261202)
    cp.set_defaults(fn=cmd_claude_pilot)
    ct = sub.add_parser("crossenc-time", help="seconds per window on this machine, and the estimate for change C")
    ct.add_argument("--steps", type=int, default=3)
    ct.set_defaults(fn=cmd_crossenc_time)
    for name, fn, h in (
        ("crossenc-prep", cmd_crossenc_prep, "write the cross-encoder job inputs"),
        ("crossenc-run", cmd_crossenc_run, "run contender 3 on prepared inputs"),
        ("crossenc-report", cmd_crossenc_report, "estimates for contender 3, logged to MLflow"),
    ):
        sp = sub.add_parser(name, help=h)
        sp.add_argument("--work", required=True)
        sp.set_defaults(fn=fn)
        if name == "crossenc-run":
            sp.add_argument("--device", default=None)
            sp.add_argument("--revision", default=None)
            sp.add_argument("--topics", default=",".join(str(t) for t in D.TOPICS))
        if name == "crossenc-report":
            sp.add_argument("--usd-per-hour", type=float, required=True, help="the job machine's rate (all attempts are counted)")
    args = ap.parse_args(argv)
    args.fn(args)
