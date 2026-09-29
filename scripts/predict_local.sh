#!/bin/sh
set -eu

repo_root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo_root"
if [ ! -s .live_fetcher_secret ]; then
    echo "No local fetch secret. Start scripts/run_live_fetcher_local.sh first." >&2
    exit 1
fi

secret=$(tr -d '\r\n' < .live_fetcher_secret)
url=${LIVE_FETCHER_URL:-http://127.0.0.1:7860}
curl --fail --show-error -i -X POST \
    -H "X-Fetch-Secret: $secret" \
    "$url/predict"
