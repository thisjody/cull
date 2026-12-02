"""Overlapping 512-token windows over a document (PREREGISTRATION.md, change B).

Under the cross-encoder's tokenizer, a window is 512 tokens including the
request and the three special tokens ("[CLS] request [SEP] window [SEP]"), so it
holds L = 512 - request_tokens - 3 document tokens. Consecutive windows overlap
by 25% (stride L - L//4). A document has at most MAX_WINDOWS windows; text past
the last one is not read, and the document is counted as over the cap.
Documents are first cut to MAX_CHARS characters. An empty document has one empty
window.

Each window is kept both as token ids (for the cross-encoder) and as the
character span it covers (for the dense rerun, which re-embeds the same spans).
Nothing here logs text.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

WINDOW = 512
SPECIAL_TOKENS = 3
MAX_WINDOWS = 16
MAX_CHARS = 100_000
PARAMS = {"window": WINDOW, "overlap": 0.25, "max_windows": MAX_WINDOWS, "max_chars": MAX_CHARS}


def doc_tokens_per_window(request_tokens: int) -> int:
    n = WINDOW - request_tokens - SPECIAL_TOKENS
    if n < 1:
        raise ValueError("request too long for the window")
    return n


def stride(length: int) -> int:
    return length - length // 4


def windows_needed(n_tokens: int, length: int) -> int:
    """Windows needed to read every token, before the cap."""
    if n_tokens <= length:
        return 1
    return 1 + math.ceil((n_tokens - length) / stride(length))


@dataclass(frozen=True)
class DocWindows:
    ids: tuple[tuple[int, ...], ...]  # document token ids per window
    spans: tuple[tuple[int, int], ...]  # (start, end) characters of each window
    n_tokens: int  # document tokens (after the MAX_CHARS cut)
    over_cap: bool  # more than MAX_WINDOWS windows were needed


def split(token_ids: Sequence[int], offsets: Sequence[tuple[int, int]], length: int, max_windows: int = MAX_WINDOWS) -> DocWindows:
    n = len(token_ids)
    need = windows_needed(n, length)
    take = min(need, max_windows)
    step = stride(length)
    ids, spans = [], []
    for i in range(take):
        a = i * step
        b = min(a + length, n)
        ids.append(tuple(token_ids[a:b]))
        spans.append((offsets[a][0], offsets[b - 1][1]) if b > a else (0, 0))
    return DocWindows(tuple(ids), tuple(spans), n, need > max_windows)


def window_docs(tokenizer, texts: Sequence[str], length: int, max_windows: int = MAX_WINDOWS, batch: int = 64) -> list[DocWindows]:
    """Windows for each text, under `tokenizer` (a fast tokenizer with offsets)."""
    out: list[DocWindows] = []
    for i in range(0, len(texts), batch):
        chunk = [t[:MAX_CHARS] for t in texts[i : i + batch]]
        enc = tokenizer(chunk, add_special_tokens=False, return_offsets_mapping=True, truncation=False, verbose=False)
        for ids, offs in zip(enc["input_ids"], enc["offset_mapping"], strict=True):
            out.append(split(ids, offs, length, max_windows))
    return out


def over_cap_share(docs: Sequence[DocWindows]) -> dict:
    k = sum(d.over_cap for d in docs)
    n = len(docs)
    return {"docs": n, "over_cap": k, "pct": round(100.0 * k / n, 2) if n else None, "windows": sum(len(d.ids) for d in docs)}
