"""Period rows lost when a long table was split (F-154). Pure.

A table can hold two periods, the second introduced by a row whose only cell is a date
("December 31, 2024"). Splitting repeats the column heading, which names the first
period, but not that row, so later pieces show one period's figures under another's
date. The stored chunks are frozen; the period is restored where their text is read.
"""

from __future__ import annotations

import re

PERIOD_ROW = re.compile(
    r"(?:(?:three|six|nine|twelve)\s+months\s+ended\s+|(?:12|24|36|13|26|39)\s+weeks\s+ended\s+)?"
    r"(?:january|february|march|april|may|june|july|august|september|october|november|december)"
    r"\s+\d{1,2},?\s*\d{4}", re.I)  # fmt: skip


def _period(line: str) -> str | None:
    cells = [c.strip() for c in line.strip().strip("|").split("|")]
    cells = [c for c in cells if c]
    return cells[0] if len(cells) == 1 and PERIOD_ROW.fullmatch(cells[0]) else None


def carried_periods(rows: list[tuple[str, str]]) -> dict[str, str]:
    """{chunk_id: period} for pieces of a split table that open inside a period
    introduced in an earlier piece. `rows`: (chunk_id, text) of table chunks."""
    tables: dict[tuple[str, str], list[tuple[int, str, str]]] = {}
    for cid, text in rows:
        accession, start, _ = cid.split(":")
        block, _, part = start.partition(".")
        tables.setdefault((accession, block), []).append((int(part or 0), cid, text))
    out: dict[str, str] = {}
    for pieces in tables.values():
        current = None
        for _, cid, text in sorted(pieces):
            lines = [x for x in text.split("\n") if x.startswith("|")]
            body = lines[2:]
            if current and body and _period(body[0]) is None:
                out[cid] = current
            for line in body:
                current = _period(line) or current
    return out


def with_period(text: str, period: str | None) -> str:
    """The chunk text with its lost period stated above the table."""
    if period is None:
        return text
    head, sep, table = text.partition("\n|")
    note = (f"[This table continues from an earlier piece. Rows down to the next date row are "
            f"for {period}, whatever date the column headings show.]")  # fmt: skip
    return f"{head}\n{note}{sep}{table}"
