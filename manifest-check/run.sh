#!/usr/bin/env bash
# Live, read-only run on a validator host running postfiatd in Docker.
# Usage: sudo ./run.sh <validator master key> [container] [public RPC URL] [out.json]
# Calls only `manifest` and `server_info`. Nothing is written inside the container;
# the admin server_info is piped straight from `docker exec` into the checker.
set -euo pipefail
KEY="${1:?master key}"; C="${2:-postfiatd}"; PUB="${3:-https://rpc.testnet.postfiat.org}"; OUT="${4:-}"
here="$(cd "$(dirname "$0")" && pwd)"
args=(check --key "$KEY" --source "local=http://127.0.0.1:5005" --source "public=$PUB" --admin-server-info -)
[ -n "$OUT" ] && args+=(--json "$OUT")
docker exec "$C" curl -s -m 20 localhost:5005 -d '{"method":"server_info"}' \
  | python3 "$here/manifest_rotation_check.py" "${args[@]}"
