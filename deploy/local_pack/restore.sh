#!/bin/sh
set -eu
pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --exit-on-error /seed/cn340.dump
psql -q -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c 'analyze'
