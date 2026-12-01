"""Parse the TREC 2010 text corpus (edrmv2txt-v2.tar.bz2) into one parquet table.

Each tar member is <custodian>_xml.zip/text_NNN/<DOCID>.txt; the document id is
the file name without .txt (attachments carry a .N suffix, as in the qrels).
Output columns: docid (str), text (str, decoded as UTF-8 with replacement), and
nbytes (int, size of the raw file). Only counts are ever printed.
"""

from __future__ import annotations

import tarfile
from collections import Counter
from pathlib import Path, PurePosixPath

import pyarrow as pa
import pyarrow.parquet as pq

SCHEMA = pa.schema([("docid", pa.string()), ("text", pa.string()), ("nbytes", pa.int64())])


def docid_from_member(name: str) -> str | None:
    p = PurePosixPath(name)
    if p.suffix != ".txt":
        return None
    return p.name[: -len(".txt")]


def parse_tar(tar_path: str | Path, out_path: str | Path, batch: int = 20_000) -> dict:
    """Stream the tar into parquet. Returns counts (no text)."""
    stats: Counter = Counter()
    seen: set[str] = set()
    out_path = Path(out_path)
    tmp = out_path.with_suffix(".parquet.part")
    writer = pq.ParquetWriter(tmp, SCHEMA, compression="zstd")
    ids: list[str] = []
    texts: list[str] = []
    sizes: list[int] = []

    def flush() -> None:
        if ids:
            writer.write_table(pa.table({"docid": ids, "text": texts, "nbytes": sizes}, schema=SCHEMA))
            ids.clear()
            texts.clear()
            sizes.clear()

    with tarfile.open(tar_path, mode="r|bz2") as tf:
        for m in tf:
            if not m.isfile():
                stats["non_file_members"] += 1
                continue
            docid = docid_from_member(m.name)
            if docid is None:
                stats["non_txt_members"] += 1
                continue
            if docid in seen:
                stats["duplicate_docids"] += 1
                continue
            f = tf.extractfile(m)
            raw = f.read() if f is not None else b""
            seen.add(docid)
            stats["docs"] += 1
            stats["bytes"] += len(raw)
            if not raw.strip():
                stats["empty_docs"] += 1
            ids.append(docid)
            texts.append(raw.decode("utf-8", errors="replace"))
            sizes.append(len(raw))
            if len(ids) >= batch:
                flush()
    flush()
    writer.close()
    tmp.rename(out_path)
    stats["attachments"] = sum(1 for d in seen if _is_attachment(d))
    return dict(stats)


def _is_attachment(docid: str) -> bool:
    # 3.<n>.<HASH> is a message; 3.<n>.<HASH>.<k> is its k-th attachment.
    return docid.count(".") >= 3
