"""End-to-end smoke on a tiny synthetic corpus (no real data, no network)."""

from __future__ import annotations

import io
import tarfile

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from cull import data as D
from cull import estimator as E
from cull import nist
from cull.contenders import bm25
from cull.corpus import parse_tar
from cull.corpus_access import text_getter
from cull.pipeline import linear_topic

TOPIC = 206
REL_WORDS = "analyst rating coverage stock downgrade"
NON_WORDS = "lunch golf parking schedule weather"


def make_world(tmp_path, n=400, seed=0):
    rng = np.random.default_rng(seed)
    docids = [f"3.{i}.SYN" for i in range(n)]
    rel = rng.random(n) < 0.15
    texts = [
        " ".join(rng.choice((REL_WORDS if r else NON_WORDS).split(), size=12)) + " " + " ".join(rng.choice(NON_WORDS.split(), size=6))
        for r in rel
    ]
    # tar.bz2 shaped like the real one
    tpath = tmp_path / "c.tar.bz2"
    with tarfile.open(tpath, "w:bz2") as tf:
        for d, t in zip(docids, texts, strict=True):
            b = t.encode()
            info = tarfile.TarInfo(f"edrm-enron-v2_x_xml.zip/text_000/{d}.txt")
            info.size = len(b)
            tf.addfile(info, io.BytesIO(b))
    strata = np.where(np.arange(n) < 100, 100, 1000000)
    judged = (strata == 100) | (rng.random(n) < 0.3)
    labels = np.where(judged, rel.astype(int), -1)
    qrels = pd.DataFrame({"topic": TOPIC, "docid": docids, "stratum": strata, "label": labels})
    seed_idx = list(range(100, 160))
    seed = pd.DataFrame(
        {"docid_2009": [docids[i] for i in seed_idx], "topic": TOPIC, "label": rel[seed_idx].astype(int), "docid": [docids[i] for i in seed_idx]}
    )
    return tpath, qrels, seed


def test_smoke_end_to_end(tmp_path):
    tpath, qrels, seed = make_world(tmp_path)
    cpath = tmp_path / "corpus.parquet"
    stats = parse_tar(tpath, cpath)
    assert stats["docs"] == 400
    corpus = pq.read_table(cpath).to_pandas()

    sample = E.build_sample(qrels, D.seed_ids(seed, TOPIC))
    assert not set(sample.docids) & D.seed_ids(seed, TOPIC)

    # BM25 over the whole tiny collection, looked up for the sample
    retr = bm25.build_index(corpus["text"].tolist())
    full = bm25.score_all(retr, "analyst coverage of the stock rating")
    pos = {d: i for i, d in enumerate(corpus["docid"])}
    sb = np.array([full[pos[d]] for d in sample.docids])
    eb = E.bootstrap_recall(sample, sb, k=0.3 * len(qrels), reps=200)
    assert 0.0 <= eb.lo <= eb.recall <= eb.hi <= 1.0
    assert eb.recall > 0.5  # the synthetic relevant docs share the query's words

    sl, info = linear_topic(seed, TOPIC, sample, lambda ids: text_getter(cpath, ids))
    assert info["train_docs"] == 60
    el = E.bootstrap_recall(sample, sl, k=0.3 * len(qrels), reps=200)
    assert el.recall > 0.5

    # Run-file writer: one line per document, ranks 1..n, estP in [0, 1]
    run = tmp_path / "synA"
    nist.write_run(run, {TOPIC: (corpus["docid"].to_numpy(dtype=object), full)}, "synA")
    lines = run.read_text().splitlines()
    assert len(lines) == 400
    ranks = [int(x.split()[3]) for x in lines]
    assert ranks == list(range(1, 401))
    assert all(0.0 <= float(x.split()[4]) <= 1.0 for x in lines)


def test_parse_table_fixture(tmp_path):
    p = tmp_path / "x.table"
    p.write_text(
        "==== Topic 206 ====\n"
        "Documents returned     Relevant     Nonrelevant    Estmated Rel   Estimated Non\n"
        "     10 (0.000)       5 (0.006)       5 (0.000)       9 (0.010)       1 (0.000)\n"
        "  20000 (0.029)     674 (0.778)   19326 (0.028)     700 (0.800)   19300 (0.028)\n"
        " 685592 (1.000)     866 (1.000)  684726 (1.000)     875 (1.000)  684717 (1.000)\n"
    )
    out = nist.parse_table(p)
    assert out[206]["recall"] == 0.778
    assert out[206]["n"] == 685592
    assert out[206]["r_total"] == 866
