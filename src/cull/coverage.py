"""Coverage: how many judged and seed ids resolve to a corpus document. Counts only."""

from __future__ import annotations

import pandas as pd


def _is_attachment(docid: str) -> bool:
    return docid.count(".") >= 3


def _resolve(ids: set[str], corpus: set[str]) -> dict:
    missing = ids - corpus
    return {
        "ids": len(ids),
        "in_corpus": len(ids) - len(missing),
        "missing": len(missing),
        "missing_attachments": sum(1 for d in missing if _is_attachment(d)),
        "missing_messages": sum(1 for d in missing if not _is_attachment(d)),
    }


def coverage(qrels: pd.DataFrame, seed: pd.DataFrame, corpus: set[str], topics) -> dict:
    out: dict = {"corpus_docs": len(corpus), "topics": {}}
    for t in topics:
        q = qrels[qrels["topic"] == t]
        s = seed[seed["topic"] == t]
        judged = set(q.loc[q["label"] >= 0, "docid"])
        seed_all = set(s["docid"])
        seed01 = set(s.loc[s["label"].isin([0, 1]), "docid"])
        out["topics"][t] = {
            "qrels_rows": _resolve(set(q["docid"]), corpus),
            "corpus_docs_not_in_qrels": len(corpus - set(q["docid"])),
            "judged": _resolve(judged, corpus),
            "seed_all_labels": _resolve(seed_all, corpus),
            "seed_labelled_0_1": _resolve(seed01, corpus),
            "seed_rows_by_label": {int(k): int(v) for k, v in s["label"].value_counts().sort_index().items()},
            "seed_2009_ids_differing_from_2010_ids": int((s["docid_2009"] != s["docid"]).sum()),
            "seed_judged_overlap": len(seed_all & judged),
        }
    return out
