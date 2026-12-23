"""Period rows lost at a table split (F-154). Synthetic tables."""

from __future__ import annotations

from api.query.table_periods import carried_periods, with_period

HEAD = "[BAC | 10-Q]\n[Table: Losses | in millions]\n|  | Total March 31, 2025 |\n|---|---|\n"


def test_a_later_piece_takes_the_period_row_of_an_earlier_one():
    rows = [
        ("0-1:750.0:750.0", HEAD + "| Agency | 1 |"),
        ("0-1:750.1:750.1", HEAD + "| Total | 2 |\n|  | December 31, 2024 |  |\n| Agency | 3 |"),
        ("0-1:750.2:750.2", HEAD + "| Total | 4 |"),
        ("0-1:751.0:751.0", HEAD + "| Another table | 5 |"),
    ]
    assert carried_periods(rows) == {"0-1:750.2:750.2": "December 31, 2024"}
    assert carried_periods(list(reversed(rows))) == {"0-1:750.2:750.2": "December 31, 2024"}


def test_a_piece_that_opens_with_its_own_period_row_needs_no_note():
    rows = [
        ("0-1:9.0:9.0", HEAD + "|  | Three Months Ended June 30, 2024 |  |\n| A | 1 |"),
        ("0-1:9.1:9.1", HEAD + "| Three Months Ended June 30, 2023 |  |\n| A | 2 |"),
        ("0-1:9.2:9.2", HEAD + "| Balance June 30, 2023 | 7 |"),
    ]
    assert carried_periods(rows) == {"0-1:9.2:9.2": "Three Months Ended June 30, 2023"}


def test_the_note_is_added_above_the_table_only_when_needed():
    text = HEAD + "| Total | 4 |"
    assert with_period(text, None) == text
    out = with_period(text, "December 31, 2024")
    assert out.replace(out.split("\n")[2] + "\n", "") == text
    assert "for December 31, 2024" in out.split("\n")[2]
