"""Read ids and texts from corpus.parquet. Text never leaves the process."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

import pyarrow.compute as pc
import pyarrow.parquet as pq


def corpus_ids(path: str | Path) -> list[str]:
    return pq.read_table(path, columns=["docid"])["docid"].to_pylist()


def load_texts(path: str | Path, ids: Iterable[str]) -> dict[str, str]:
    """{docid: text} for the requested ids that exist in the corpus."""
    want = sorted(set(ids))
    t = pq.read_table(path, columns=["docid", "text"], filters=pc.field("docid").isin(want))
    return dict(zip(t["docid"].to_pylist(), t["text"].to_pylist(), strict=True))


def text_getter(path: str | Path, ids: Iterable[str]):
    """A get_text(ids) callable over a preloaded subset; unknown ids read as ''."""
    texts = load_texts(path, ids)

    def get_text(req: list[str]) -> list[str]:
        return [texts.get(i, "") for i in req]

    get_text.known = frozenset(texts)  # type: ignore[attr-defined]
    return get_text
