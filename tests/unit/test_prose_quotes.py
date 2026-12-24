"""The committed quotes that stand in for prose evidence ids (scripts/chunk_replay.py)."""

from __future__ import annotations

from api.config import REPO_ROOT
from scripts.chunk_replay import DATASETS, QUOTES
from scripts.eval_run import read_jsonl


def test_each_quoted_item_follows_its_gold_evidence_sets():
    items = {
        (name, i["item_id"]): i["gold_evidence_sets"]
        for name, (path, _) in DATASETS.items()
        for i in read_jsonl(REPO_ROOT / path)
    }
    rows = read_jsonl(QUOTES)
    assert len(rows) == len({(r["dataset"], r["item_id"]) for r in rows}) == 97
    for row in rows:
        gold = items[(row["dataset"], row["item_id"])]
        for part, ids in zip(row["sets"], gold, strict=True):
            assert part["quotes"] or part["tables"]
            assert set(part["tables"]) <= set(ids)
            assert {q["accession"] for q in part["quotes"]} <= {i.split(":", 1)[0] for i in ids}
