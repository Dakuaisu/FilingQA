#!/bin/sh
# Runs in the Postgres image: restore the corpus snapshot once, after migrations.
# Both values come from the same snapshot manifest.
set -e
case "${SNAPSHOT_ARCHIVE:?archive name required}" in
  *[!A-Za-z0-9._-]*|.*) printf '%s\n' 'Invalid snapshot archive name' >&2; exit 1 ;;
esac
ARCHIVE="/snapshot/$SNAPSHOT_ARCHIVE"
export PGPASSWORD="$POSTGRES_PASSWORD"
PSQL="psql -h ${PGHOST:-db} -U $POSTGRES_USER -d $POSTGRES_DB -v ON_ERROR_STOP=1 -tA"
got=$(sha256sum "$ARCHIVE" | cut -d' ' -f1)
if [ "$got" != "$EXPECTED_SHA256" ]; then
  echo "refusing $ARCHIVE: sha256 $got != recorded $EXPECTED_SHA256" >&2
  exit 1
fi
if [ "$($PSQL -c 'SELECT count(*) FROM chunks')" != "0" ]; then
  echo "chunks already present; not restoring again"
  exit 0
fi
pg_restore -h "${PGHOST:-db}" -U "$POSTGRES_USER" -d "$POSTGRES_DB" --data-only --single-transaction \
  --disable-triggers "$ARCHIVE"
$PSQL -c "REINDEX INDEX chunks_hnsw" -c "ANALYZE"
echo "restored $ARCHIVE"
