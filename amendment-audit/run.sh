#!/usr/bin/env bash
# Collect read-only RPC snapshots and run the audit. Usage: sudo bash run.sh [OUTDIR]
# Admin view comes from inside the container (docker exec … curl 127.0.0.1:5005); nothing is
# written inside the container: responses are piped to OUTDIR on the host.
set -euo pipefail
CONTAINER=${CONTAINER:-postfiatd}
ADMIN=${ADMIN:-http://127.0.0.1:5005}
PUBLIC_URL=${PUBLIC_URL:-https://rpc.testnet.postfiat.org}
OUT=${1:-$(mktemp -d)}
HERE=$(cd "$(dirname "$0")" && pwd)
IDX=7DB0788C020F02780A673DC74757F23823FA3014C1866E72CC4CD8B226CD6EF4
LE='{"method":"ledger_entry","params":[{"index":"'$IDX'","ledger_index":"validated"}]}'
admin() { docker exec "$CONTAINER" curl -s -m 15 "$ADMIN" -d "$1"; }
pub()   { curl -s -m 20 "$PUBLIC_URL" -H 'Content-Type: application/json' -d "$1"; }
mkdir -p "$OUT"
admin '{"method":"feature"}'     > "$OUT/local_feature.json"     || true
admin "$LE"                      > "$OUT/local_ledger_entry.json" || true
admin '{"method":"server_info"}' > "$OUT/local_server_info.json"  || true
pub   '{"method":"feature"}'     > "$OUT/public_feature.json"     || true
pub   "$LE"                      > "$OUT/public_ledger_entry.json" || true
rc=0
python3 "$HERE/amendment_audit.py" \
  --local-feature "$OUT/local_feature.json" --local-ledger "$OUT/local_ledger_entry.json" \
  --local-server-info "$OUT/local_server_info.json" \
  --public-feature "$OUT/public_feature.json" --public-ledger "$OUT/public_ledger_entry.json" \
  > "$OUT/report.json" || rc=$?
# server_info carries host-identifying fields: keep only what the audit uses
python3 - "$OUT/local_server_info.json" <<'PY'
import json, sys
p = sys.argv[1]
try:
    i = json.load(open(p))["result"]["info"]
    keep = {k: i[k] for k in ("build_version", "server_state", "amendment_blocked") if k in i}
    json.dump({"result": {"status": "success", "info": keep, "_note": "trimmed by run.sh"}}, open(p, "w"))
except Exception as e:
    print("trim failed:", e, file=sys.stderr)
PY
echo "out=$OUT audit_rc=$rc"
exit $rc
