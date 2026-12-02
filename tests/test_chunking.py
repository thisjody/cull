"""Change B: overlapping windows (no real data, no network)."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from cull import chunking as C


def test_window_lengths_per_request():
    # 206, 201, 202 requests are 122, 35 and 44 tokens under the cross-encoder tokenizer.
    assert [C.doc_tokens_per_window(q) for q in (122, 35, 44)] == [387, 474, 465]
    assert C.stride(400) == 300  # 25% overlap


def _offsets(n):
    return [(3 * i, 3 * i + 2) for i in range(n)]  # "ab " per token


@settings(max_examples=200, deadline=None)
@given(st.integers(0, 3000), st.integers(4, 60), st.integers(1, 16))
def test_windows_cover_the_document_up_to_the_cap(n, length, cap):
    ids = list(range(n))
    d = C.split(ids, _offsets(n), length, cap)
    need = C.windows_needed(n, length)
    assert len(d.ids) == min(need, cap)
    assert d.over_cap == (need > cap)
    assert all(len(w) <= length for w in d.ids)
    step = C.stride(length)
    # consecutive windows overlap by length - stride tokens (when both are full)
    for a, b in zip(d.ids, d.ids[1:]):
        if len(a) == length:
            assert a[step:] == b[: length - step]
    read = {t for w in d.ids for t in w}
    if not d.over_cap:
        assert read == set(ids)  # every token read
    else:
        assert read == set(range(len(read)))  # a prefix of the document
    # spans are the windows' character extents
    for w, (s, e) in zip(d.ids, d.spans):
        if w:
            assert (s, e) == (3 * w[0], 3 * w[-1] + 2)


def test_empty_document_has_one_empty_window():
    d = C.split([], [], 10)
    assert d.ids == ((),) and d.spans == ((0, 0),) and not d.over_cap


def test_over_cap_share_counts():
    docs = [C.split(list(range(n)), _offsets(n), 10, 2) for n in (5, 10, 20, 40)]
    s = C.over_cap_share(docs)
    assert s["docs"] == 4 and s["over_cap"] == 2 and s["pct"] == 50.0


def test_dense_max_window_scores():
    import numpy as np

    from cull.contenders import dense

    emb = np.array([[1.0, 0.0], [0.0, 1.0], [0.6, 0.8], [0.8, 0.6]])
    owner = np.array([0, 0, 1, 2])
    s = dense.max_window_scores(emb, owner, 3, np.array([0.0, 1.0]))
    assert s.tolist() == [1.0, 0.8, 0.6]
