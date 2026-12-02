#!/bin/sh
# Local keyless compose smoke against the same rebuild snapshot as CI.
set -eu
cd "$(dirname "$0")/.."

fetch() { curl --noproxy '*' --max-time 15 "$@"; }

check_http() {
    api="http://127.0.0.1:${API_PORT:-18000}"
    web="http://127.0.0.1:${WEB_PORT:-13000}"
    fetch -fsS "$api/api/v1/health" >/dev/null
    page=$(fetch -fsS "$web/")
    printf '%s\n' "$page" | grep -q 'Ask the filings'
    page=$(fetch -fsS "$web/corpus")
    printf '%s\n' "$page" | grep -q 'data-testid="corpus-totals"'
    # A stable chunk from the frozen rebuild (also used by the source-panel fixture).
    chunk='0000320193-23-000106:337.0:337.0'
    detail=$(fetch -fsS "$web/web-api/chunks/$chunk")
    printf '%s\n' "$detail" | grep -Fq "$chunk"
    response=$(fetch -sS -w '\n%{http_code}' -H 'Content-Type: application/json' \
        -d '{"question":"What were inventories?"}' "$api/api/v1/query")
    test "${response##*"
"}" = 503
    printf '%s\n' "$response" | grep -q 'ANTHROPIC_API_KEY is not configured'
    printf '%s\n' 'deploy-check: ok'
}

case "${1:-}" in
    --http-only) check_http; exit ;;
    --snapshot-info)
        exec "${PYTHON:-python3}" -m scripts.corpus_snapshot inspect "${SNAPSHOT_DIR:-build}" ;;
    '') ;;
    *) printf '%s\n' 'unknown deploy-check option' >&2; exit 2 ;;
esac

values=$("${PYTHON:-python3}" -m scripts.corpus_snapshot inspect "${SNAPSHOT_DIR:-build}")
export SNAPSHOT_ARCHIVE="${values%%"
"*}" EXPECTED_SHA256="${values##*"
"}"
SNAPSHOT_DIR=$(cd "${SNAPSHOT_DIR:-build}" && pwd)
export SNAPSHOT_DIR

temp=$(mktemp -d)
SOURCE_ROOT="$temp/source"
export SOURCE_ROOT
compose() { docker compose --env-file /dev/null -p "filingqa-smoke-$$" -f deploy/compose.yaml "$@"; }
trap 'rm -rf "$temp"' EXIT
mkdir "$SOURCE_ROOT"
# Read tracked paths without refreshing the Git index. Copy their working-tree
# bytes; untracked datasets, runs and local credentials never reach the builder.
git --no-optional-locks ls-files -z -- .dockerignore pyproject.toml api eval scripts infra \
    deploy/api.Dockerfile deploy/entrypoint.sh web ':!web/e2e' > "$temp/paths"
tar --null -T "$temp/paths" -cf "$temp/source.tar"
tar -xf "$temp/source.tar" -C "$SOURCE_ROOT"
trap 'compose down -v >/dev/null 2>&1 || true; rm -rf "$temp"' EXIT

# Explicit local-only settings. Runtime verifier/provider selection for a live
# deploy is independent of this no-model smoke check.
export FILINGQA_PROSE_CHECK=nli ANTHROPIC_API_KEY= LANGFUSE_PUBLIC_KEY= LANGFUSE_SECRET_KEY=
compose up -d --build --wait --wait-timeout 900
check_http
