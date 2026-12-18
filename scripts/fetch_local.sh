#!/bin/sh
set -eu

repo_root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$repo_root"
if [ "$#" -ne 1 ] || { [ "$1" != morning ] && [ "$1" != afternoon ]; }; then
    echo "Usage: scripts/fetch_local.sh morning|afternoon" >&2
    exit 2
fi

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

python=.venv-browser/bin/python
if [ ! -x "$python" ]; then
    echo "Settrade browser environment is missing. Install src/live_fetcher/requirements_browser.txt first." >&2
    exit 1
fi
exec "$python" -m src.live_fetcher.operations.collect_settrade --session "$1"
