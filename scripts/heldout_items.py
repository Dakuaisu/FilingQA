"""Render held-out questions as eval items for the corpus that is loaded.

python -m scripts.heldout_items eval/heldout/heldout_v2_source.jsonl OUT.jsonl

The source file keeps evidence as character ranges (eval/evidence_spans.py). The output
is what scripts.eval_run reads: the same items with this corpus's chunk ids.
"""

from __future__ import annotations

import json
import sys
from functools import cache, partial
from pathlib import Path

import psycopg

from api.db import connect
from eval.evidence_spans import ChunkText, evidence_sets
from eval.generate.schema import FIELDS, validate_item


def filing_chunks(conn: psycopg.Connection, accession: str) -> list[ChunkText]:
    rows = conn.execute(
        "SELECT chunk_id, chunk_type, char_start, char_end, raw_text FROM chunks"
        " WHERE accession = %s ORDER BY char_start, chunk_id",
        (accession,),
    )
    return [ChunkText(*r) for r in rows]


def main() -> None:
    source, out = Path(sys.argv[1]), Path(sys.argv[2])
    rows = [json.loads(x) for x in source.read_text(encoding="utf-8").split("\n") if x.strip()]
    items = []
    with connect() as conn:
        chunks_of = cache(partial(filing_chunks, conn))
        for row in rows:
            sets = evidence_sets(row["evidence"], chunks_of) if row["evidence"] else []
            row["gold_evidence_sets"] = sets
            row["gold_accessions"] = sorted({c.split(":", 1)[0] for s in sets for c in s})
            item = {name: row[name] for name in FIELDS}
            if errors := validate_item(item):
                raise SystemExit(f"{item['item_id']}: {errors}")
            items.append(item)
    with out.open("x", encoding="utf-8") as fh:
        fh.writelines(json.dumps(i, ensure_ascii=False) + "\n" for i in items)
    pairs = sum(len(s) > len(r["evidence"]) for r in rows for s in r["gold_evidence_sets"][:1])
    print(f"wrote {len(items)} items to {out}; quotes cut across two chunks: {pairs}")


if __name__ == "__main__":
    main()
