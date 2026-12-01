"""Format checks for the qrels and seed readers (synthetic fixtures)."""

from __future__ import annotations

import pytest

from cull import data as D


def test_read_qrels(tmp_path):
    p = tmp_path / "q"
    p.write_text("206:3.1.A 100 1\n206:3.1.A.1 1000000 -1\n201:3.2.B 10000 0\n200:3.3.C 1000 0\n")
    q = D.read_qrels(p)
    assert sorted(q["topic"].unique()) == [201, 206]
    assert set(q.columns) == {"topic", "docid", "stratum", "label"}
    assert q.loc[q["docid"] == "3.1.A.1", "label"].item() == -1


@pytest.mark.parametrize("line", ["206:3.1.A 500 1\n", "206:3.1.A 100 2\n", "2063.1.A 100 1\n"])
def test_read_qrels_rejects_unknown(tmp_path, line):
    p = tmp_path / "q"
    p.write_text(line)
    with pytest.raises((D.FormatError, ValueError)):
        D.read_qrels(p)


def test_read_seed(tmp_path):
    p = tmp_path / "s.csv"
    p.write_text("3.1.A_abc,206,1,3.1.A.1\n3.2.B,206,-2,3.2.B\n3.3.C,207,0,3.3.C\n")
    s = D.read_seed(p)
    assert list(s["docid"]) == ["3.1.A.1", "3.2.B"]
    with pytest.raises(D.FormatError):
        p.write_text("3.1.A,206,7,3.1.A\n")
        D.read_seed(p)


def test_sha256sums(tmp_path):
    p = tmp_path / "S"
    p.write_text("ab  x.csv\ncd  y.gz\n")
    assert D.read_sha256sums(p) == {"x.csv": "ab", "y.gz": "cd"}
