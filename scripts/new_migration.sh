#!/usr/bin/env bash
set -euo pipefail

message="${1:-}"
if [[ -z "$message" ]]; then
  echo "Usage: scripts/new_migration.sh \"describe schema change\"" >&2
  exit 1
fi

if [[ -z "${DATABASE_URL:-}" ]]; then
  echo "DATABASE_URL is required before generating migrations." >&2
  exit 1
fi

alembic revision --autogenerate -m "$message"
