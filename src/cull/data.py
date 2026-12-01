"""Readers for the TREC 2010 Legal Track learning-task judgments and seed set.

Formats, as observed in the files NIST and the track coordinators publish:

qrels.t10legallearn: one line per (topic, document), for all 685,592 documents
of each of the 8 topics:
    TOPIC:DOCID STRATUM LABEL
STRATUM is the evaluation stratum, one of 100, 1000, 10000, 1000000 (pool depth;
1000000 is "the rest of the collection"). LABEL is -1 (not sampled for judging),
0 (judged not relevant) or 1 (judged relevant).

seed.csv: the training documents given to 2010 participants:
    DOCID_2009,TOPIC,LABEL,DOCID
DOCID_2009 is the identifier the document had in the 2009 collection (attachments
carry a _<md5> suffix there); DOCID is the 2010 identifier, the one the qrels and
the corpus use. LABEL is 1 (relevant), 0 (not relevant), -1 or -2. The 0/1 rows
match, exactly, the seed-set sizes in Table 2 of the 2010 overview; the -1 and -2
rows are not counted there and the guidelines do not define them, so they are
never used as labels. All seed rows for a topic, whatever their label, are
excluded from that topic's scored set, because participants saw them.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

TOPICS: tuple[int, ...] = (206, 201, 202)
N_COLLECTION = 685_592
STRATA: tuple[int, ...] = (100, 1000, 10000, 1000000)
QREL_LABELS = (-1, 0, 1)
SEED_LABELS = (-2, -1, 0, 1)


class FormatError(ValueError):
    """A data file did not match the documented format."""


def read_qrels(path: str | Path, topics: tuple[int, ...] | None = TOPICS) -> pd.DataFrame:
    """Read the learning-task qrels. Returns columns topic, docid, stratum, label."""
    df = pd.read_csv(
        path,
        sep=" ",
        header=None,
        names=["key", "stratum", "label"],
        dtype={"key": str, "stratum": "int64", "label": "int64"},
        engine="c",
    )
    parts = df["key"].str.split(":", n=1, expand=True)
    if parts.shape[1] != 2 or parts[1].isna().any():
        raise FormatError("qrels key is not TOPIC:DOCID")
    df["topic"] = parts[0].astype("int64")
    df["docid"] = parts[1]
    df = df.drop(columns="key")
    bad_s = set(df["stratum"].unique()) - set(STRATA)
    if bad_s:
        raise FormatError(f"unexpected qrels strata: {sorted(bad_s)}")
    bad_l = set(df["label"].unique()) - set(QREL_LABELS)
    if bad_l:
        raise FormatError(f"unexpected qrels labels: {sorted(bad_l)}")
    if df.duplicated(["topic", "docid"]).any():
        raise FormatError("duplicate (topic, docid) rows in qrels")
    if topics is not None:
        df = df[df["topic"].isin(topics)]
    return df[["topic", "docid", "stratum", "label"]].reset_index(drop=True)


def read_seed(path: str | Path, topics: tuple[int, ...] | None = TOPICS) -> pd.DataFrame:
    """Read seed.csv. Returns columns docid_2009, topic, label, docid."""
    df = pd.read_csv(
        path,
        header=None,
        names=["docid_2009", "topic", "label", "docid"],
        dtype={"docid_2009": str, "topic": "int64", "label": "int64", "docid": str},
    )
    if df.isna().any().any():
        raise FormatError("seed.csv has empty fields")
    bad = set(df["label"].unique()) - set(SEED_LABELS)
    if bad:
        raise FormatError(f"unexpected seed labels: {sorted(bad)}")
    if topics is not None:
        df = df[df["topic"].isin(topics)]
    return df.reset_index(drop=True)


def seed_ids(seed: pd.DataFrame, topic: int) -> frozenset[str]:
    """Every document listed in the topic's seed set, whatever its label."""
    return frozenset(seed.loc[seed["topic"] == topic, "docid"])


@dataclass(frozen=True)
class TrainingSet:
    docids: tuple[str, ...]
    labels: tuple[int, ...]
    n_rows_01: int  # seed rows labelled 0 or 1, before de-duplication
    n_duplicate: int  # rows dropped as exact duplicates (same docid, same label)
    n_conflicting_docs: int  # docids labelled both 0 and 1; dropped entirely


def training_set(seed: pd.DataFrame, topic: int) -> TrainingSet:
    """The topic's labelled seed documents: label 0 or 1 only, one row per docid.

    A docid can appear more than once (several 2009 documents matched to one 2010
    document). Repeats with the same label collapse to one row; a docid labelled
    both 0 and 1 is dropped, since its label is unknown.
    """
    s = seed[(seed["topic"] == topic) & seed["label"].isin([0, 1])]
    n_rows = len(s)
    per_doc = s.groupby("docid")["label"].agg(["nunique", "first", "size"])
    conflicting = per_doc[per_doc["nunique"] > 1]
    keep = per_doc[per_doc["nunique"] == 1].sort_index()
    n_dup = int((keep["size"] - 1).sum())
    return TrainingSet(
        docids=tuple(keep.index),
        labels=tuple(int(x) for x in keep["first"]),
        n_rows_01=n_rows,
        n_duplicate=n_dup,
        n_conflicting_docs=len(conflicting),
    )


def read_sha256sums(path: str | Path) -> dict[str, str]:
    """Parse a sha256sum listing into {filename: digest}."""
    out: dict[str, str] = {}
    for line in Path(path).read_text().splitlines():
        if line.strip():
            digest, name = line.split(maxsplit=1)
            out[name.strip().lstrip("*")] = digest
    return out
