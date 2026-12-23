.PHONY: help install db-up db-down db-psql migrate lint fmt test eval eval-fast eval-gate \
	restore-corpus-snapshot serve web-dev web-build deploy-check

# Targets are added as the modules behind them land.

help:
	@echo "install   install the package plus dev extras"
	@echo "db-up     start Postgres (pgvector/pg16) and wait for it"
	@echo "db-down   stop Postgres, keeping the volume"
	@echo "db-psql   open a psql shell"
	@echo "migrate   apply pending migrations from infra/migrations/"
	@echo "lint      ruff check + ruff format --check"
	@echo "fmt       ruff format + ruff check --fix"
	@echo "test      pytest, excluding network-marked tests"
	@echo "eval      verify the freeze, run the eval over the candidates, print the report"
	@echo "eval-fast the 60-item fast subset on the same pipeline, then eval-gate"
	@echo "eval-gate eval/compare.py: build/eval_fast.json vs thresholds and main_fast_haiku55 baseline"
	@echo "serve     the HTTP API (PRD 9) on localhost:8000; docs at /docs"
	@echo "web-dev   the frontend (PRD 10) on localhost:3000 against API_BASE (default :8000)"
	@echo "web-build production build of the frontend"
	@echo "deploy-check build both images, run them on the snapshot, hit /health and Ask"

install:
	python -m pip install -e ".[dev]"

db-up:
	docker compose up -d --wait postgres

db-down:
	docker compose stop postgres

db-psql:
	docker compose exec postgres psql -U filingqa -d filingqa

migrate:
	python -m api.db

lint:
	ruff check .
	ruff format --check .
	cd web && npm run lint && npm run typecheck

fmt:
	ruff format .
	ruff check --fix .

test:
	pytest -m "not network"
	cd web && npm run test:e2e

# One full eval run (PRD 11.4): freeze check first, then every candidate item.
# The report records the backend and the evaluation dataset.
# Resume a stopped run with: python -m scripts.eval_run --resume RUN_ID
eval:
	python -m scripts.verify_freeze
	python -m scripts.eval_run --run

# PRD 11.5 fast eval for PRs: the committed 60-item subset (eval/fast_subset_v2.yaml)
# on the same pipeline, then the gate against a baseline from the same subset (F-12).
# The gate exits non-zero on any failed or pending gated metric.
eval-fast:
	rm -f build/eval_fast.json build/eval_fast.md
	python -m scripts.verify_freeze $(VERIFY_FLAGS)
	python -m scripts.eval_run --run --dataset eval/datasets/golden_v1.jsonl --subset eval/fast_subset_v2.yaml --report-out build/eval_fast.json
	$(MAKE) eval-gate

eval-gate:
	python -m eval.compare --report build/eval_fast.json --baseline eval/baselines/main_fast_haiku55.json \
		--thresholds eval/thresholds.yaml --md build/eval_gate.md

# CI restores the frozen corpus from the snapshot archive (scripts/corpus_snapshot.py),
# checked against the sha256 in SNAPSHOT_MANIFEST, then verify_freeze --snapshot.
# CI uses the rebuild archive (api/corpus_snapshot_rebuild.yaml), the database every
# published result ran on; it is hosted as release corpus-snapshot-90d2ed368790 (F-135).
SNAPSHOT_MANIFEST ?= api/corpus_snapshot_rebuild.yaml
SNAPSHOT_ARCHIVE ?= build/corpus_snapshot_rebuild.dump
restore-corpus-snapshot:
	python -m scripts.corpus_snapshot restore $(SNAPSHOT_ARCHIVE) --manifest $(SNAPSHOT_MANIFEST)

# PRD 9 API.
serve:
	uvicorn api.server:app --port 8000


# PRD 10 frontend (web/, npm). Run `make serve` first; generated text carries the
# dev banner whenever the API says the answer is a development answer.
web-dev:
	cd web && npm run dev

web-build:
	cd web && npm run build


# Deployment config test (F-143): both images built and run locally against the
# previously verified rebuild snapshot; no model credentials.
deploy-check:
	sh deploy/check.sh
