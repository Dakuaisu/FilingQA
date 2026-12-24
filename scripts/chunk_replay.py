"""Does the gold evidence reach the generator on the loaded corpus? Nothing is generated.

python -m scripts.chunk_replay OUT.jsonl          # all answerable items
python -m scripts.chunk_replay OUT.jsonl prose    # only items whose evidence is prose

Replays the routed pipeline with the router answers that two published runs saved, so
corpora with different chunks can be compared on the same questions. The reranker's timeout
is off, because a timeout depends on how busy the machine is.

Chunk ids change with the chunker, so prose evidence is found by its quote in the filing
(eval/datasets/prose_quotes_v1.jsonl). Table evidence keeps its ids: a table part is named
by its table and position. Items already in OUT are skipped.
"""

from __future__ import annotations

import sys
from functools import cache, partial
from pathlib import Path

from api import pipeline
from api.config import REPO_ROOT, eval_run, generation
from api.db import connect
from api.generate.generator import Answer
from eval.evidence_spans import evidence_sets
from eval.metrics.retrieval import sufficiency_at_k
from scripts.eval_run import append, read_jsonl
from scripts.heldout_items import filing_chunks

QUOTES = REPO_ROOT / "eval" / "datasets" / "prose_quotes_v1.jsonl"
# dataset -> (its items, the run whose router answers are replayed)
DATASETS = {
    "golden_v1": ("eval/datasets/golden_v1.jsonl", "7f1687f4d53a"),
    "heldout_v1_1": ("eval/heldout/heldout_v1_1.jsonl", "4e27318011f2"),
}
NO_ANSWER = {"answer_claims": [], "sufficient_evidence": False, "abstain_reason": "replay"}


def main() -> None:
    out, prose_only = Path(sys.argv[1]), "prose" in sys.argv[2:]
    quoted = {(r["dataset"], r["item_id"]): r["sets"] for r in read_jsonl(QUOTES)}
    done = {(r["dataset"], r["item_id"]) for r in read_jsonl(out)}
    with connect() as conn:
        conn.autocommit = True
        tokens = dict(conn.execute("SELECT chunk_id, token_count FROM chunks").fetchall())
        chunks_of = cache(partial(filing_chunks, conn))
        ctx = pipeline.Context(conn, pipeline.SERVED_PIPELINE)
        ctx.rrcfg = {**ctx.rrcfg, "timeout_ms": float("inf")}

        for dataset, (path, run) in DATASETS.items():
            results = read_jsonl(REPO_ROOT / "eval" / "runs" / f"{run}.results.jsonl")
            routed = {r["item_id"]: r["router"]["response"] for r in results}
            for item in read_jsonl(REPO_ROOT / path):
                key = (dataset, item["item_id"])
                sets = item["gold_evidence_sets"]
                if not sets or key in done or (prose_only and key not in quoted):
                    continue
                if key in quoted:
                    sets = [
                        [*found, *part["tables"]]
                        for part in quoted[key]
                        for found in evidence_sets([[q] for q in part["quotes"]], chunks_of)
                    ]
                if missing := {c for s in sets for c in s} - tokens.keys():
                    raise SystemExit(f"{item['item_id']}: no such chunk {sorted(missing)}")

                def replayed(prompt, question, gen, tier, route=routed[item["item_id"]]):
                    if question is None:
                        return Answer(route, None, 0, 0)
                    return Answer("", None, 0, 0, structured=NO_ANSWER)

                pipeline.call_model = replayed
                r = pipeline.answer_question(conn, ctx, item["question"], generation(), eval_run())
                given = r["generator_input"]
                append(out, {
                    "dataset": dataset, "item_id": item["item_id"],
                    "question_type": item["question_type"],
                    "evidence": "prose" if key in quoted else "table",
                    "reached_generator": any(set(s) <= set(given) for s in sets),
                    "in_top_10": sufficiency_at_k(r["retrieved"], sets, 10),
                    "generator_tokens": sum(tokens[c] for c in given),
                })  # fmt: skip
    rows = read_jsonl(out)
    print(f"{len(rows)} items; evidence reached the generator for "
          f"{sum(r['reached_generator'] for r in rows)}")  # fmt: skip


if __name__ == "__main__":
    main()
