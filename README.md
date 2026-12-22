# FilingQA

Ask a question about the 10-K and 10-Q filings of eight US companies and get an
answer broken into claims, each citing the filing chunk it came from, each
checked against that chunk and, for figures, against the filing's own XBRL data;
when the filings do not support an answer, it says so. The pipeline exists to be
measured: the evaluation harness, and the CI gate built on it, is the point.
Full specification in [`docs/PRD.md`](docs/PRD.md).

## Architecture

1. **Ingest** EDGAR filings and XBRL facts; inline-XBRL spans are captured before
   the HTML is flattened (`api/ingest/`, `api/parse/ixbrl.py`).
2. **Chunk** by document structure, tables whole, every chunk headed with its
   company, form, period and section (`api/chunk/`).
3. **Retrieve** with exact dense search plus BM25, fused by RRF
   (`api/query/retrieve.py`, `api/query/bm25.py`).
4. **Route**: a small model classifies intent and extracts companies and periods;
   periods are resolved to fiscal years in code, not by the model
   (`api/query/router.py`).
5. **Rerank** with a cross-encoder, a score floor and a timeout that falls back
   to the fused order (`api/query/rerank.py`).
6. **Generate** schema-enforced claims, each with citations and a figure object
   (`api/generate/claims.py`).
7. **Verify** numeric grounding against the cited chunk
   (`api/verify/grounding.py`), figures against the cited filing's XBRL fact
   (`api/verify/xbrl_check.py`), and prose with an LLM judging one cited chunk
   at a time (NLI remains configurable for comparison).
8. **Decide** PASS / PARTIAL / ABSTAIN from the checks (`api/verify/verdict.py`).
9. **Serve** the same function the eval runs (`api/pipeline.py`, `api/server.py`,
   `web/`).
10. **Measure** per source and gate it (`eval/runner.py`, `eval/compare.py`).

## What is hard here

What the build found, not what the PRD predicted:

- **Finding the right filing is not enough.** XBRL-templated questions often
  miss the evidence chunk because of ranking or retrieval budget (F-138).
  LLM-seeded questions reuse their source chunk's words, flattering keyword
  retrieval (F-110). The [retrieval ablation](docs/RESULTS.md#retrieval-ablation--373f11f1949c)
  separates the slices and reports the reviewed subset separately.
- **Natural phrasing exposed a verifier failure.** Of 30 answerable questions,
  19 ended in abstention. In [eight verifier abstentions](eval/runs/35b3efbbfd5d.natural_phrasing_diagnosis.json),
  seven already had a complete accepted evidence set in the generator input.
  Better retrieval alone would not address that pattern. In the [saved-answer re-verification](docs/RESULTS.md#2026-11-26--owner-decision-single-chunk-prose-support-fallback),
  natural-phrasing abstentions went from **19/30 to 11/30**. No retrieval,
  reranking, or generation was repeated, and the newly retained answers were
  not separately scored for correctness.
- **Reranking trades gains on one slice for losses on another.** In the
  [paired replay](eval/runs/paired-rerank-83be50a9dd79.json), BGE with the floor
  off beat no reranker on the model-drafted handwritten slice (39/60 vs 35/60)
  but lost on seeded questions (57/72 vs 67/72) and overall (208/332 vs 216/332).
  The replay did not test the served 0.30 floor; quality and latency still need
  a paired test on a quiet machine.
- **Fiscal-year conventions:** NVIDIA's year ending January 2026 is fiscal 2026,
  Target's is fiscal 2025; a model asked to pick the year picked wrong
  confidently, so periods are resolved from the filings' own dates (F-119).
- **Scale captions:** "in millions" does not cover per-share rows, and many
  tables state no scale at all (F-90).
- **Restatements versus rounding:** the facts feed drops XBRL precision, so a
  rounded figure and a real restatement look alike (F-47).

## Metrics

### Haiku 4.5 — published results

Frozen `golden_v1` run [`13fc0fa4eb72`](docs/RESULTS.md#golden-v1-final-run-13fc0fa4eb72-real), classified as **real**, not a CI gate pass. Served generation models: `claude-haiku-4-5-20251001` and `claude-sonnet-5-5` ([run report](eval/runs/13fc0fa4eb72.json)). Values are rounded to three decimals; N/A means the artifact stores null, not zero. Answer correctness is the normalized mean over eligible judged answers, not a rate over every question ([judged report](eval/runs/13fc0fa4eb72.judged.json)). RESULTS row IDs are in source-column order.

Generation temperature was not pinned (F-60). No per-query price is available (F-134), so cost is N/A, not zero.

| Metric | xbrl_auto | llm_seeded | handwritten | aggregate | RESULTS rows |
|---|---|---|---|---|---|
| Sufficiency@10 | 0.710 | 0.958 | 0.717 | 0.765 | R-545, R-557, R-569, R-581 |
| Faithfulness (pre) | 0.899 | 0.937 | 0.903 | 0.911 | R-550, R-562, R-574, R-586 |
| Claim retention | 0.899 | 0.937 | 0.903 | 0.911 | R-551, R-563, R-575, R-587 |
| Citation coverage | 1.000 | 1.000 | 1.000 | 1.000 | R-552, R-564, R-576, R-588 |
| Answer correctness | 0.932 | 0.948 | 0.933 | 0.937 | R-611, R-606, R-601, R-596 |
| False-answer rate | N/A | N/A | 0.000 | 0.000 | R-554, R-566, R-578, R-590 |
| Over-abstention rate | 0.260 | 0.083 | 0.300 | 0.229 | R-555, R-567, R-579, R-591 |
| XBRL contradiction rate | 0.013 | 0.000 | 0.000 | 0.008 | R-553, R-565, R-577, R-589 |

### Haiku 5.5 — local results

Full `golden_v1` run `89e7ef633136` (392 items) and fast-subset run
`4a3c87067afa` (60 items) are complete and judged. Served generation models:
`claude-haiku-5-5` and `claude-sonnet-5-5`; only the small tier changed. The
per-source tables and the gate comparison are in
[RESULTS](docs/RESULTS.md#haiku-55-frozen-evaluation--local-results).

- **Not a controlled comparison with Haiku 4.5.** Both 5.5 runs used one
  evaluator (identical pipeline source hash) with verifier and provenance
  changes made after the 4.5 runs, so the evaluator changed as well as the
  model. Those changes were uncommitted when the runs started (the run metadata
  records commit `2f6b113` and `pipeline_dirty: true`) and were committed
  afterwards as `623ef4c..faebfac`, whose pipeline source hash is the same.
- **Full run, aggregate:** answer correctness 0.900 over 241 judged answers,
  Sufficiency@10 0.741, faithfulness (pre) 0.886, over-abstention 0.274.
- **False answers appeared.** 2 of 60 unanswerable questions were answered
  (false-answer rate 0.033); the Haiku 4.5 run answered none.
- **The fast gate still fails:** 15 pass, 4 fail, 2 pending against the
  unchanged `eval/baselines/main_fast.json`. The failures are aggregate and
  handwritten over-abstention (0.235 and 0.222, maximum 0.15), XBRL-auto
  Sufficiency@10 (0.767, minimum 0.90) and the aggregate faithfulness delta
  (0.903 against 0.923, limit -0.02).
- **Both false answers were investment-advice questions, and the router now
  declines them** (F-145, commit `7725387`). All five advice items decline end to
  end in `7dd1cae096b9`. The full-run numbers above predate that change.
- **Fast run after the router change, `a93b7ff8111d`:** 16 pass, 3 fail, 2
  pending. Aggregate over-abstention is 0.255 and answer correctness 0.963. Eight
  of the ten verdict changes from `4a3c87067afa` happened on identical generator
  input, so small differences between fast runs are not evidence of a change.
- Reranking fell back to fused order on 90/392 full-run items and 6/60 fast-run
  items (4/60 in `a93b7ff8111d`), so all three results are hardware-dependent.
- Generation temperature was not pinned (F-60) and cost is N/A (F-134).

The earlier run `ef31dd964d32` stopped at 58 of 392 items on older code. Its
files are local only, not committed, and contribute to no result above.

## Reproduce

- To inspect the published numbers without running models, use the linked reports above.
- To run the full frozen evaluation, first verify the corpus with `python -m scripts.verify_freeze` (`--snapshot` for a restored, verified snapshot), then run `python -m scripts.eval_run --run --dataset eval/datasets/golden_v1.jsonl`. This creates a new run; it does not reproduce the published run byte for byte.
- `make eval` instead verifies the corpus and runs the default candidate datasets.
- `make eval-fast` runs the committed 60-item frozen subset and then `make eval-gate`, which compares against the matching `eval/baselines/main_fast.json` and fails on failed or pending metrics. The published full run is not that baseline.

### Haiku 5.5 run procedure

From the repository root, with the intended corpus database selected, run
the following in Bash. The example verifies corpus and input identities first
and keeps all exported reports and start logs in a new directory. It does not
write a baseline or replace any existing Haiku 4.5 report.

```bash
(
  set -euo pipefail
  dataset=eval/datasets/golden_v1.jsonl
  subset=eval/fast_subset_v2.yaml
  shasum -a 256 -c <<'SHA256'
7d17972fa7e54c6f9cba64e26c5d7c27d021b58ac3a6ec355d1342a5ba4ec74a  eval/datasets/golden_v1.jsonl
2afc47d430f1c32345c3a0fab6ac8b72ec44c7239c90a79505fad010676fc696  eval/fast_subset_v2.yaml
SHA256
  python -m scripts.verify_freeze --snapshot
  unset FILINGQA_GENERATION_BACKEND FILINGQA_TIER_SMALL FILINGQA_TIER_LARGE
  export FILINGQA_TIER_SMALL=claude-haiku-5-5
  python -c 'from api.config import generation; g = generation(); assert (g["tier_small"], g["tier_large"]) == ("claude-haiku-5-5", "claude-sonnet-5-5")'
  mkdir -p build
  out=$(mktemp -d build/haiku55.XXXXXX)

  run_and_judge() {
    local name=$1 id
    shift
    python -m scripts.eval_run --run --dataset "$dataset" "$@" \
      --report-out "$out/$name.as-run.json" | tee "$out/$name.start.log" || return
    id=$(awk '/^run [0-9a-f]+: backend / && length($2) == 13 {
      id = substr($2, 1, 12); n++
    } END { if (n != 1) exit 1; print id }' "$out/$name.start.log") || return
    printf '%s\n' "$id" > "$out/$name.run-id"
    python -m scripts.judge score "$id" --dataset "$dataset" || return
    python -m scripts.eval_run --report "$id" --dataset "$dataset" \
      --report-out "$out/$name.$id.judged.json"
  }

  run_and_judge full
  run_and_judge fast --subset "$subset"
  printf 'Reports and run IDs: %s\n' "$out"
)
```

For a local raw corpus rather than a restored snapshot, use
`python -m scripts.verify_freeze` without `--snapshot`. The saved full and
fast IDs come from their own runner start lines, not from existing artifacts.

## Status

**Latest frozen result: `13fc0fa4eb72`.** It ran on the rebuilt corpus, not a verified equivalent of the original snapshot. Reranking timed out and fell back to fused order on **142/392 items** ([RESULTS](docs/RESULTS.md#golden-v1-final-run-13fc0fa4eb72-real), R-583; [dataset manifest](eval/datasets/golden_v1_manifest.json)), making the result hardware-dependent. The earlier [35b3efbbfd5d](eval/runs/35b3efbbfd5d.json) remains the before run.

Natural-phrasing abstentions fell from **19/30 to 9/30**, and aggregate over-abstention from **0.256 to 0.229** ([before](eval/runs/35b3efbbfd5d.json), [fresh run](eval/runs/13fc0fa4eb72.json)). These are different runs, not the saved-answer replay described above; the change is not a controlled causal estimate.

### Where the gate stands

- **The gate still fails.** The first 60-item frozen fast baseline, [`e3e380984bad`](eval/baselines/main_fast.json), has SHA-256 `2037f5967f8e4448257740b3863dc1bfe829f86cda46c065c6cc618f2f92731f`. Comparing it to itself yields **16 pass, 3 fail, 2 pending** ([RESULTS](docs/RESULTS.md#first-frozen-fast-baseline-e3e380984bad)). The failures are aggregate over-abstention `0.21568627450980393` and handwritten over-abstention `0.4444444444444444` (both maximum `0.15`), and XBRL-auto Sufficiency@10 `0.8` (minimum `0.9`). Natural-phrasing gap (formula unresolved, F-20) and cost (no per-query price, F-134) are pending. This local comparison does not establish a CI pass or supply a hosted corpus snapshot (F-135).
- Candidate worksheet review is complete. The frozen `golden_v1` dataset has
  **392 items** (`eval/datasets/golden_v1_manifest.json`). The `handwritten`
  slice contains model-drafted items, so the freeze does not resolve the
  independent-authorship requirement (F-103).
- The separate `openai/gpt-6.2-sol` answer-correctness judge reached **Cohen's kappa of 0.818** against the
  owner labels (`eval/judge/verdicts_v1.jsonl`, `eval/judge/labels_v1.yaml`).
- The [single-chunk support judge](docs/RESULTS.md#2026-11-26--owner-decision-single-chunk-prose-support-fallback)
  is now the default because NLI's selected threshold was nearly open despite
  AUC 0.766 (`eval/nli/auc_v1.json`). The support judge reached **Cohen's kappa of
  0.908** on just 40 seeded-prose pairs, seven negative. A prior review naming
  the same model matches all recorded labels, so label independence is not
  established. This measures claim support, not answer correctness.
- BGE remains at a **0.30** score floor pending the quiet-machine test. The
  [floor sweep](eval/runs/4b5036b69ca0.f112.json) covered reviewed answerables
  but no handwritten answerables; recovery from floor-induced abstentions is
  not established (F-112). Timeout fallback uses hybrid ordering without the floor.

**Historical dashboard snapshot** (the dashboard configuration predates the
current status above): Config 3 retrieval run `7fa009acac95` reported aggregate
Sufficiency@10 0.537 (threshold 0.82), xbrl_auto 0.375 (0.90), and llm_seeded
0.928 (0.80). These are unreviewed candidate retrieval results, not gated scores.
The [historical dashboard configuration](eval/dashboard.yaml) retains its original pending and owner-blocked lists. Its evaluation notes included:

- faithfulness, claim retention, citation coverage and the abstention rates (the NLI threshold needs 40 owner labels, F-125)
- answer correctness (judge labels, F-105)
- the natural-phrasing gap and every handwritten-slice threshold (hand-written items, F-103)

Those statements describe the older dashboard snapshot, not current blockers;
the newer review, judge validation and NLI results are recorded above.

**PASS is a faithfulness verdict, never a correctness claim.** The verifier
checks each claim against the evidence it cites (PRD 7.5); whether the answer
addresses the question is measured separately by numeric accuracy and the
validated judge. Reports print the two side by side (F-133).

### What waits on the owner

- Demonstrate the deliberate-regression PR with its failing-check and PR-comment screenshot; the matching fast-eval baseline is already committed.
- Independently authored handwritten items and their provenance (unanswerable, adversarial, natural phrasing, comparison); the frozen model-drafted items do not meet this requirement (F-103).
- Hosting the corpus snapshot for CI (exact command in the finding) (F-135).
- Non-blocking owner review of the XBRL concept synonym map (F-127).
- Deploy: hosted snapshot, pgvector Postgres, Fly.io and Vercel accounts, runtime credentials, deployment, first live trace verification, and public URL (F-143).

**Historical dashboard owner-blocked snapshot** (not the current list above):

| Item | Finding |
|---|---|
| Hand-written eval items (unanswerable, adversarial, natural phrasing, comparison) | F-103 |
| Human review of the candidates; the golden-set freeze; ablations run only on reviewed items | F-104, F-106 |
| Judge validation labels | F-105 |
| NLI gate labels (40 pairs, `eval/nli/label_sheet_v1.md`) | F-125 |
| Rerank score-floor calibration | F-112 |
| Hosting the corpus snapshot for CI (exact command in the finding) | F-135 |
| Review of the XBRL concept synonym map | F-127 |
| Deploy: Fly.io and Vercel accounts, LangFuse keys, the deploy itself and the public URL (exact commands in the finding) | F-143 |

Dense search is exact on a fixed corpus (F-136). The reranker runs on whatever device is present; a run where it hit
its timeout is marked hardware-dependent, and a GPU CI runner is the owner's
cost decision (F-137). Everything decided so
far is in [`docs/TRADEOFFS.md`](docs/TRADEOFFS.md); every finding, open or
resolved, in [`docs/OPEN.md`](docs/OPEN.md); the build log in
[`docs/WORKLOG.md`](docs/WORKLOG.md).

## Known limitations

- Six 10-Ks are not in the index: JPMorgan Chase's three and Exxon Mobil's
  three. Their MD&A and financial statements sit in an appended annual-report
  section that the parser does not follow, so they were quarantined at the corpus
  freeze (F-66, F-70). Their 10-Qs are in the corpus; there are no 10-K
  questions for JPM or XOM. The Corpus screen lists the six filings.

## Deploy

What exists: Docker images for the API (`deploy/api.Dockerfile`, which checks
the frozen filing list and statuses, parser and chunker versions, embeddings,
snapshot row counts, and span links for covered offsets before serving) and the frontend
(`web/Dockerfile`), `deploy/compose.yaml` running both on Postgres restored from
the corpus snapshot, hosting manifests (`deploy/fly.toml` for the API,
`web/vercel.json` for the frontend), and LangFuse tracing that sends nothing
without keys. `make deploy-check` builds from tracked working-tree files and
uses `api/corpus_snapshot_rebuild.yaml` to verify the archive in `build/`. The
local check exercises API health, Ask, Corpus, a chunk through the web proxy,
and a keyless query. This compose check has not been rerun against the rebuild;
the earlier keyless Space smoke against that archive is described below. Every
secret is an environment variable. Use a tracked source export for other image
builds so local run files do not enter the context.

The local ARM64 keyless Docker Space smoke succeeded: the public rebuild archive
verified at 104,546,952 bytes and SHA-256
`90d2ed368790411a1be607f3e0a9bbadc735a6cd7035ba65625d9c1dbedb6b16`, restored
22,354 embedded chunks, and passed the snapshot freeze check. Health, corpus
summary and metrics returned HTTP 200; a keyless query returned HTTP 503 before
model loading. This is not a hosted deployment or a model-backed query; the
initial cached build had zero-byte files and a no-cache rebuild was needed.

What waits on the owner: hosting the snapshot, a Postgres, Fly.io and Vercel
accounts, runtime credentials, the deploy itself and the public
URL. The exact commands are in `docs/OPEN.md` F-143. There is no public URL yet.

## Local setup

Requires Postgres 18 with the `vector` extension available, and Python 3.11+.

```bash
python -m pip install -e ".[dev]"
cp .env.example .env      # set DATABASE_URL, and SEC_USER_AGENT to a real email
make migrate
```

`make migrate` applies everything in `infra/migrations/` in filename order and
records each file in `schema_migrations`, so re-running it is a no-op.

If you do not have a local Postgres, `make db-up` starts one in Docker
(`pgvector/pgvector:pg18`) matching the default DSN in `.env.example`.

## Development

```bash
make lint
make test
```

## Documents

- [`docs/PRD.md`](docs/PRD.md) — the specification
- [`docs/TRADEOFFS.md`](docs/TRADEOFFS.md) — decisions taken, and deferred PRD
  defects logged against the phase where they have to be resolved
