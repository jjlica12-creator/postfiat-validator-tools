#!/bin/sh
# run_live.sh: one recorded, read-only run on a validator host.
# usage: sh run_live.sh [container] [rpc-url] [last]      (DOCKER="sudo docker" if needed)
# Reads `docker inspect` and the node log count before and after, and the `ledger` RPC in
# between. Changes nothing.
set -eu
C=${1:-postfiatd}
URL=${2:-http://localhost:5005}
LAST=${3:-900}
DOCKER=${DOCKER:-docker}
HERE=$(cd "$(dirname "$0")" && pwd)

state() {
  # status, start time, restart count, image and one hash over all container settings.
  # The settings themselves are never printed.
  $DOCKER inspect "$C" | python3 -c '
import hashlib, json, sys
d = json.load(sys.stdin)[0]
cfg = [d["Config"], d["HostConfig"], sorted(d.get("Mounts", []), key=lambda m: m.get("Destination", ""))]
h = hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()
print("status=%s started=%s restarts=%s image=%s settings_sha256=%s" % (
    d["State"]["Status"], d["State"]["StartedAt"], d["RestartCount"], d["Image"][7:19], h))'
}
run() { echo "+ $*"; "$@"; echo "  exit=$?"; }

echo "== txfail live run, $(date -u '+%Y-%m-%d %H:%M:%S') UTC =="
echo "+ python3 --version"; python3 --version
echo "+ RPC methods named in the tool:"; grep -n '"method"' "$HERE/txfail.py"
BEFORE=$(state); echo "container before: $BEFORE"
T0=$(date -u '+%Y-%m-%dT%H:%M:%SZ')
echo "+ python3 txfail.py selftest | tail -n 1"; python3 "$HERE/txfail.py" selftest | tail -n 1
run python3 "$HERE/txfail.py" collect --rpc-url "$URL" --last "$LAST" --out raw.json
run python3 "$HERE/txfail.py" report
run python3 "$HERE/txfail.py" check
AFTER=$(state); echo "container after:  $AFTER"
echo "+ WRN/ERR/FTL lines in the node log since the run started:"
$DOCKER logs --since "$T0" "$C" 2>&1 | grep -c ':WRN\|:ERR\|:FTL' || true
if [ "$BEFORE" = "$AFTER" ]; then echo "container state identical before and after: yes"
else echo "container state identical before and after: NO"; fi
echo "+ sha256sum raw.json REPORT.md result.json"; sha256sum raw.json REPORT.md result.json
echo "== finished $(date -u '+%Y-%m-%d %H:%M:%S') UTC =="
