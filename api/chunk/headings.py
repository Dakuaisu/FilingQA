"""Headings a table restates part-way down, so a split does not lose them (F-154).

BAC, JPM, XOM and others print two periods in one table: the figures for one, then a
row such as "December 31, 2024" or "Nine Months Ended September 30 | 2023 | 2022", then
the figures for the other. Splitting repeats the column labels, which name the first
period, so without these rows a later part shows its figures under the wrong date.

Only rows the filing prints are repeated; nothing is inferred.
"""

from __future__ import annotations

import re

from api.parse.tables import is_nil, is_value

_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
)
_YEAR = re.compile(r"(?:19|20)\d\d")
# A whole cell that is a date or period: "2023", "March 31, 2025 (in millions)",
# "Nine Months Ended", "As of or for the six months ended June 30,".
_PERIOD = re.compile(
    r"(?:(?:as of|at)(?: (?:or|and) for)?\s+(?:the\s+)?)?"
    r"(?:(?:(?:three|six|nine|twelve|\d+)\s+(?:months|weeks)|(?:fiscal\s+)?(?:years?|quarter))"
    r"\s+ended(?:\s+|$))?"
    rf"(?:{_MONTH}\s+\d{{1,2}}(?:,?\s*{_YEAR.pattern})?|{_YEAR.pattern})?,?"
    r"(?:\s*,?\s*\([^()]*\))*",
    re.I,
)
_NOT_MEANINGFUL = {"NM", "NA", "N/M", "N/A"}
_LONGEST_CELL = 80  # a longer cell is a sentence that mentions a date, not a heading


def _is_period(cell: str) -> bool:
    has_words = re.search(r"[a-z]{3}|\d{4}", cell, re.I)
    return bool(has_words) and not cell.startswith("(") and bool(_PERIOD.fullmatch(cell))


def _is_figures(cell: str) -> bool:
    """One or more printed figures: some value columns merge several ("$3,014 $(730)")."""
    tokens = cell.replace("$ ", "$").split()
    return bool(tokens) and all(
        is_nil(t.strip("$%")) or t in _NOT_MEANINGFUL or (is_value(t) and not _YEAR.fullmatch(t))
        for t in tokens
    )


def _is_wide(row: list[str]) -> bool:
    return sum(bool(c) for c in row[1:]) >= 2


def heading_blocks(body: list[list[str]], last_year: int) -> list[range]:
    """Body rows that restate the table's period, with the headings printed around them.

    A block is a run of rows without figures, cut after its last period or column-heading
    row so that a section label below it ("Commercial:") is left out. `last_year` keeps
    out rows of future years: PFE's patent table lists expiry years, not periods.
    """

    def names_period(row: list[str]) -> bool:
        years = [int(y) for cell in row for y in _YEAR.findall(cell)]
        return (
            any(_is_period(c) for c in row if c)
            and all(y <= last_year for y in years)
            and max(len(c) for c in row) <= _LONGEST_CELL
        )

    blocks: list[range] = []
    start = 0
    while start < len(body):
        end = start
        while end < len(body) and not any(_is_figures(c) for c in body[end][1:]):
            end += 1
        run = range(start, end)
        if end < len(body) and any(names_period(body[i]) for i in run):
            last = max(i for i in run if names_period(body[i]) or _is_wide(body[i]))
            blocks.append(range(start, last + 1))
        start = end + 1
    return blocks


def carried_rows(body: list[list[str]], blocks: list[range], first: int) -> list[int]:
    """The heading rows a part starting at body row `first` needs above it: the last
    block before it, and, when that block is only a date, the column headings restated
    before that."""
    before = [range(b.start, min(b.stop, first)) for b in blocks if b.start < first]
    if not before:
        return []
    last = list(before[-1])
    if not any(_is_wide(body[i]) for i in last):
        for block in reversed(before[:-1]):
            wide = [i for i in block if _is_wide(body[i])]
            if wide:
                return wide + last
    return last
