#!/bin/sh
set -eu

repo_root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo_root"

env_file=${LIVE_FETCHER_ENV_FILE:-.env.local}
if [ -z "${LIVE_FETCHER_ENV_FILE:-}" ] && [ ! -f "$env_file" ]; then
    env_file=.env
fi
if [ -f "$env_file" ]; then
    case "$env_file" in
        /*) ;;
        *) env_file="./$env_file" ;;
    esac
    set -a
    # shellcheck disable=SC1090
    . "$env_file"
    set +a
fi

missing=""
for name in SUPABASE_URL SUPABASE_SERVICE_ROLE_KEY; do
    eval "value=\${$name-}"
    if [ -z "$value" ]; then
        missing="$missing $name"
    fi
done
if [ -n "$missing" ]; then
    echo "Missing local environment variables:$missing" >&2
    echo "Put them in .env.local or .env, or export them before running this script." >&2
    exit 1
fi

if [ ! -s .live_fetcher_secret ]; then
    umask 077
    python3.11 -c 'import secrets; print(secrets.token_urlsafe(32))' > .live_fetcher_secret
fi
export FETCH_ENDPOINT_SECRET=$(tr -d '\r\n' < .live_fetcher_secret)
export PORT=${PORT:-7860}

echo "Starting local Settrade dashboard API on http://127.0.0.1:${PORT}"
echo "Run scripts/fetch_local.sh morning or afternoon in another terminal to collect snapshots."
exec python3.11 -m src.live_fetcher.operations.server
