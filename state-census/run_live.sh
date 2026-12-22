#!/bin/sh
# run_live.sh: one recorded, read-only run on a validator host.
# usage: sh run_live.sh OLDER_LEDGER_HASH [container] [rpc-url]   (DOCKER="sudo docker" if needed)
# Reads `docker inspect` and the node log count before and after, and the `ledger` and
# `ledger_data` RPC methods in between. Writes only into the current folder. Changes nothing
# on the node.
set -eu
HASH=${1:?give the hash of the older ledger}
C=${2:-postfiatd}
URL=${3:-http://localhost:5005}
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
idx() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["ledger"]["ledger_index"])' "$1"; }
run() { echo "+ $*"; "$@"; echo "  exit=$?"; }

echo "== census live run, $(date -u '+%Y-%m-%d %H:%M:%S') UTC =="
echo "+ python3 --version"; python3 --version
echo "+ RPC methods named in the tool:"; grep -n 'call("\|"method"' "$HERE/census.py" | grep -v 'def \|lambda\|asked'
BEFORE=$(state); echo "container before: $BEFORE"
T0=$(date -u '+%Y-%m-%dT%H:%M:%SZ')
echo "+ python3 census.py selftest"; python3 "$HERE/census.py" selftest
run python3 "$HERE/census.py" collect --rpc-url "$URL" --ledger-hash "$HASH" --out rawA.json
run python3 "$HERE/census.py" collect --rpc-url "$URL" --ledger-index validated --out rawB.json
A=$(idx rawA.json); B=$(idx rawB.json)
run python3 "$HERE/census.py" fees --rpc-url "$URL" --first $((A + 1)) --last "$B" --out fees.json
run python3 "$HERE/census.py" report --raw rawA.json --newer rawB.json --fees fees.json
run python3 "$HERE/census.py" check --raw rawA.json --newer rawB.json --fees fees.json
AFTER=$(state); echo "container after:  $AFTER"
echo "+ WRN/ERR/FTL lines in the node log since the run started:"
$DOCKER logs --since "$T0" "$C" 2>&1 | grep -c ':WRN\|:ERR\|:FTL' || true
if [ "$BEFORE" = "$AFTER" ]; then echo "container state identical before and after: yes"
else echo "container state identical before and after: NO"; fi
echo "+ full account addresses in the saved files (pattern r + 24 to 34 base58 characters):"
grep -cE 'r[1-9A-HJ-NP-Za-km-z]{24,34}' rawA.json rawB.json fees.json REPORT.md result.json || true
echo "+ sha256sum"; sha256sum rawA.json rawB.json fees.json REPORT.md result.json
echo "== finished $(date -u '+%Y-%m-%d %H:%M:%S') UTC =="
