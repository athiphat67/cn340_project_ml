#!/bin/sh
# Build deploy/local_pack/seed from a database container. The source is only read.
# Usage: deploy/local_pack/make_seed.sh [workbench run_id to leave out ...]
#   SEED_SOURCE_DB     database container to copy (default: the developer database)
#   SEED_OUTPUTS_FROM  app container to take outputs/cache and outputs/xd_ledger from
#                      (default: this checkout's outputs/)
# For delivery, seed from the running pack so its live predictions ship with it:
#   SEED_SOURCE_DB=cn340-db-1 SEED_OUTPUTS_FROM=cn340-app-1 deploy/local_pack/make_seed.sh <test run ids>
set -eu
cd "$(dirname -- "$0")/../.."
source_db=${SEED_SOURCE_DB:-cn340-m2-durable-db}
outputs_from=${SEED_OUTPUTS_FROM:-}
work_db=cn340-pack-seed-$$
seed=deploy/local_pack/seed
for id in "$@"; do
    case $id in *[!0-9a-f-]*|'') echo "not a run id: $id" >&2; exit 1 ;; esac
done

rm -rf "$seed.new"
mkdir -p "$seed.new/outputs/cache" "$seed.new/outputs/xd_ledger"
docker run -d --rm --name "$work_db" -e POSTGRES_HOST_AUTH_METHOD=trust --network none postgres:16-alpine >/dev/null
trap 'docker stop "$work_db" >/dev/null 2>&1 || true; rm -rf "$seed.new"' EXIT
# -h: the temporary init server listens on the socket only, so this waits for the real one.
until docker exec "$work_db" pg_isready -q -h 127.0.0.1 -U postgres; do sleep 1; done

docker exec -i "$work_db" psql -q -v ON_ERROR_STOP=1 -U postgres < deploy/local_pack/roles.sql
docker exec "$source_db" pg_dump -U postgres -Fc postgres > "$seed.new/full.dump"
docker exec -i "$work_db" pg_restore -U postgres -d postgres --exit-on-error < "$seed.new/full.dump"
rm "$seed.new/full.dump"
for id in "$@"; do
    docker exec -i "$work_db" psql -q -v ON_ERROR_STOP=1 -U postgres <<SQL
set session_replication_role = replica;  -- append-only triggers protect the real database, not this copy
begin;
create temp table gone on commit drop as select attempt_id from workbench_attempts where run_id = '$id';
delete from workbench_evaluations where run_id = '$id' or attempt_id in (select attempt_id from gone);
delete from workbench_baseline_evidence where attempt_id in (select attempt_id from gone);
delete from workbench_candidate_selection_events where attempt_id in (select attempt_id from gone);
delete from workbench_delivery_mock where delivery_id in (select delivery_id from workbench_delivery_outbox where run_id = '$id');
delete from workbench_delivery_attempts where delivery_id in (select delivery_id from workbench_delivery_outbox where run_id = '$id');
delete from workbench_delivery_outbox where run_id = '$id';
delete from workbench_attempts where run_id = '$id';
delete from workbench_runs where run_id = '$id';
commit;
SQL
done
# SET's terms allow personal, non-commercial use only, so the SET web chart minutes stay
# out of the pack; each pack fetches its own (src/live_fetcher/market_data/set_web_chart.py).
docker exec -i "$work_db" psql -q -v ON_ERROR_STOP=1 -U postgres <<SQL
set session_replication_role = replica;
delete from public.market_bars_1m where source = 'set_web_chart_1m';
SQL
docker exec "$work_db" pg_dump -U postgres -Fc -Z 9 postgres > "$seed.new/cn340.dump"

# The MT5 history cache saves about 100 s on the first start; only the newest file matches the data.
if [ -n "$outputs_from" ]; then
    newest=$(docker exec "$outputs_from" sh -c 'ls -t /app/outputs/cache/pi_mt5_*.pkl.gz 2>/dev/null | head -1')
    [ -z "$newest" ] || docker cp "$outputs_from:$newest" "$seed.new/outputs/cache/"
    docker cp "$outputs_from:/app/outputs/xd_ledger/checks.jsonl" "$seed.new/outputs/xd_ledger/" 2>/dev/null || true
else
    newest=$(ls -t outputs/cache/pi_mt5_*.pkl.gz 2>/dev/null | head -1)
    [ -z "$newest" ] || cp "$newest" "$seed.new/outputs/cache/"
    [ ! -f outputs/xd_ledger/checks.jsonl ] || cp outputs/xd_ledger/checks.jsonl "$seed.new/outputs/xd_ledger/"
fi
date -u +%Y-%m-%dT%H:%M:%SZ > "$seed.new/outputs/seed_created_at.txt"
rm -rf "$seed"
mv "$seed.new" "$seed"
du -sh "$seed"
