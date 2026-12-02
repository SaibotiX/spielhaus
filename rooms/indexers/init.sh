#!/usr/bin/env bash
# rooms/indexers/init.sh — runs before every `up`, as the server's account.
# Idempotent: creates the room's state directory. Prowlarr needs no seed
# file: its URL base, port, API key, login and telemetry switch come from
# the PROWLARR__* variables in compose.yaml at every start.
set -euo pipefail
cd "$(dirname "$0")/../.."
set -a
# shellcheck disable=SC1091
. ./.env
set +a
mkdir -p data/indexers
[[ -n ${INDEXERS_API_KEY:-} && -n ${INDEXERS_PASSWORD:-} ]] || { echo "FAIL indexers INDEXERS_API_KEY or INDEXERS_PASSWORD is empty (run secrets init)" >&2; exit 1; }
