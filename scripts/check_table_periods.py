"""Does each part of a split table print the period its figures are for? (F-154)

python -m scripts.check_table_periods

Every inline-XBRL figure carries its own period. For each one in a split table, this asks
whether the part that shows it prints that period. If only another part does, splitting
lost it: the part alone shows the figure under another date, or none. Figures that no part
dates are counted apart, because the filing itself gives their period outside the table.

Reads the stored chunks and the raw filings under the data directory.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import date

from lxml import etree

from api.config import data_dir
from api.db import connect
from api.parse.ixbrl import parse_contexts

_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august",
           "september", "october", "november", "december")  # fmt: skip
_DAY = re.compile(rf"\b({'|'.join(f'{m}|{m[:3]}' for m in _MONTHS)}|sept)\.?\s+(\d{{1,2}})\b", re.I)
_YEAR = re.compile(r"\b(?:19|20)\d\d\b")


def prints_period(text: str, end: date) -> bool:
    """Whether `text` names the period ending on `end`: its year, and its month and day
    when the text prints any. Many tables print years alone."""
    years = {int(y) for y in _YEAR.findall(text)}
    days = {(month[:3].lower(), int(day)) for month, day in _DAY.findall(text)}
    # A fiscal year that ends in January or February is printed as the year it began.
    year_ok = end.year in years or (end.month <= 2 and end.year - 1 in years)
    return year_ok and (not days or (_MONTHS[end.month - 1][:3], end.day) in days)


def main() -> None:
    counts: Counter = Counter()
    with connect() as conn:
        parts: dict[tuple[str, str], dict[str, str]] = defaultdict(dict)
        for chunk_id, text in conn.execute(
            "SELECT chunk_id, text FROM chunks WHERE chunk_type = 'table'"
        ):
            accession, start, _ = chunk_id.split(":")
            # Rows only: the context line above them names the filing's period, not theirs.
            rows = "\n".join(line for line in text.split("\n") if line.startswith("|"))
            parts[(accession, start.partition(".")[0])][chunk_id] = rows
        split = {cid: table for table in parts.values() if len(table) > 1 for cid in table}

        for accession, cik in conn.execute(
            "SELECT accession, cik FROM filings WHERE parse_status = 'parsed'"
        ).fetchall():
            raw = (data_dir() / "raw" / cik / f"{accession}.htm").read_bytes()
            contexts = parse_contexts(
                etree.fromstring(raw, etree.XMLParser(recover=True, huge_tree=True))
            )
            for ref, chunk_id in conn.execute(
                "SELECT context_ref, chunk_id FROM xbrl_spans"
                " WHERE accession = %s AND chunk_id IS NOT NULL",
                (accession,),
            ).fetchall():
                context = contexts.get(ref)
                if chunk_id not in split or context is None or not context.resolves:
                    continue
                end = date.fromisoformat((context.instant or context.period_end)[:10])
                table = split[chunk_id]
                if prints_period(table[chunk_id], end):
                    counts["own part"] += 1
                elif prints_period("\n".join(table.values()), end):
                    counts["another part only"] += 1
                else:
                    counts["nowhere in the table"] += 1
    print(f"parts of split tables: {len(split):,}; figures in them: {counts.total():,}")
    print(f"  period printed in the figure's own part: {counts['own part']:,}")
    print(f"  only in another part (lost by splitting): {counts['another part only']:,}")
    print(f"  nowhere in the table: {counts['nowhere in the table']:,}")


if __name__ == "__main__":
    main()
