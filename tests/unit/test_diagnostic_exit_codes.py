from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from scripts import check_indexes, check_stored_spans


@pytest.mark.parametrize(
    ("span", "result", "total"),
    [
        ((0, 3, "123"), 0, "mismatches 0, out of range 0"),
        ((1, 4, "123"), 1, "mismatches 1, out of range 0"),
        ((1, 99, "123"), 1, "mismatches 0, out of range 1"),
    ],
)
def test_stored_span_check_status(span, result, total, tmp_path, monkeypatch, capsys):
    text = tmp_path / "normal.txt"
    text.write_text("1234", encoding="utf-8")

    def execute(sql, params=None):
        rows = [("TEST", "synthetic", str(text))] if params is None else [span]
        return SimpleNamespace(fetchall=lambda: rows)

    monkeypatch.setattr(
        check_stored_spans, "connect", lambda: nullcontext(SimpleNamespace(execute=execute))
    )
    assert check_stored_spans.main() == result
    assert total in capsys.readouterr().out


@pytest.mark.parametrize(("matching", "status"), [("self", 0), ("other", 1), (None, 1)])
def test_index_check_status_requires_self_at_zero_distance(matching, status, monkeypatch):
    def execute(sql, params=None):
        if "row_number()" in sql:
            return SimpleNamespace(fetchall=lambda: [("self", "[1,0]")])
        if "AS distance" in sql:
            return SimpleNamespace(fetchall=lambda: [(matching, 0.0)] if matching else [])
        if sql.startswith("EXPLAIN"):
            return SimpleNamespace(fetchall=lambda: [("Index Scan",)])
        if "count(*)" in sql:
            return SimpleNamespace(fetchone=lambda: (1,))
        return SimpleNamespace(fetchone=lambda: ("[1,0]",))

    monkeypatch.setattr(
        check_indexes, "connect", lambda: nullcontext(SimpleNamespace(execute=execute))
    )
    assert check_indexes.main() == status
