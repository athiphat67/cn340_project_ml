#!/bin/sh
set -eu
FETCH_ENDPOINT_SECRET=$(python -c 'import secrets; print(secrets.token_urlsafe(32))')
export FETCH_ENDPOINT_SECRET

python -m src.live_fetcher.operations.local_data serve &
tries=0
until python -m src.live_fetcher.operations.local_data status >/tmp/data-api.log 2>&1; do
    tries=$((tries + 1))
    if [ "$tries" -ge 30 ]; then
        echo "The database did not become ready:" >&2
        tail -3 /tmp/data-api.log >&2
        exit 1
    fi
    sleep 2
done
echo "Ready: open http://localhost:${CN340_PUBLIC_PORT:-7860}"
exec python -m src.live_fetcher.operations.server
