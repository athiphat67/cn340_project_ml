#!/bin/sh
set -eu

repo_root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo_root"

python=${CN340_PYTHON:-.venv/bin/python}
if [ ! -x "$python" ]; then
    echo "Project Python 3.11 environment not found at $python. Create .venv and install repository requirements first." >&2
    exit 1
fi
"$python" -c 'import sys; assert sys.version_info[:2] == (3, 11), sys.version' || {
    echo "The local workbench requires the repository Python 3.11 environment." >&2
    exit 1
}

# This launcher always targets the isolated loopback database. It never loads
# .env/.env.local, so hosted credentials cannot redirect local workbench writes.
export CN340_LOCAL_SUPABASE_URL=${CN340_LOCAL_SUPABASE_URL:-http://127.0.0.1:55441}
export CN340_LOCAL_WORKBENCH=1
unset CN340_LOCAL_SUPABASE_SERVICE_ROLE_KEY SUPABASE_SERVICE_ROLE_KEY
export SUPABASE_URL=$CN340_LOCAL_SUPABASE_URL
if ! lsof -nP -iTCP:55441 -sTCP:LISTEN >/dev/null 2>&1; then
    "$python" -m src.live_fetcher.operations.local_data serve &
    proxy_pid=$!
    trap 'kill "$proxy_pid" 2>/dev/null || true' EXIT
fi
"$python" -m src.live_fetcher.operations.local_data start

if [ ! -s .live_fetcher_secret ]; then
    umask 077
    "$python" -c 'import secrets; print(secrets.token_urlsafe(32))' > .live_fetcher_secret
fi
export FETCH_ENDPOINT_SECRET=$(tr -d '\r\n' < .live_fetcher_secret)
export PORT=${PORT:-7860}

if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "Port $PORT is already in use. Existing listener:"
    lsof -nP -iTCP:"$PORT" -sTCP:LISTEN
    echo "If this is the dashboard, open http://127.0.0.1:${PORT}. Stop only the process you recognize before restarting."
    exit 1
fi

echo "Starting local Settrade dashboard API on http://127.0.0.1:${PORT}"
echo "Local workbench database: $CN340_LOCAL_SUPABASE_URL"
exec "$python" -m src.live_fetcher.operations.server
