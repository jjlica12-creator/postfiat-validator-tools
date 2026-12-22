#!/bin/sh
# run_live.sh: one recorded, read-only run on a validator host.
# usage: sh run_live.sh LOGFILE [container]      (DOCKER="sudo docker" if needed)
# LOGFILE is the node's debug.log or a copy of it. Reads `docker inspect` before and after
# and the log file in between. Writes only into the current folder. Changes nothing on the node.
set -eu
LOG=${1:?give the path of debug.log or of a copy}
C=${2:-postfiatd}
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

echo "== validation-arrival live run, $(date -u '+%Y-%m-%d %H:%M:%S') UTC =="
echo "+ python3 --version"; python3 --version
BEFORE=$(state); echo "container before: $BEFORE"
echo "+ sha256sum LOGFILE | cut -c1-64"; sha256sum "$LOG" | cut -c1-64
run python3 "$HERE/val_arrival.py" selftest
run python3 "$HERE/val_arrival.py" extract --log "$LOG" --out events.txt.gz
run python3 "$HERE/val_arrival.py" report --events events.txt.gz --out-json result.json --out-md REPORT.md
run python3 "$HERE/val_arrival.py" check --events events.txt.gz --result result.json --report REPORT.md

echo "== second opinion with grep, awk and sort (no Python) =="
echo "+ vote lines:";              grep -c 'Validations:NFO RCLValidations: Recording vote with master key: ' "$LOG"
echo "+ own validation lines:";    grep -c 'LedgerConsensus:NFO CNF Val ' "$LOG"
echo "+ quorum lines:";            grep -c 'LedgerMaster:NFO Advancing accepted ledger to ' "$LOG"
echo "+ own validation to quorum line (matched by ledger number), first and last round left out: count and median in ns"
OWNKEY=$(grep -B1 'LedgerConsensus:NFO CNF Val ' "$LOG" | grep 'Recording vote with master key: ' | sed 's/.*master key: \([^ ]*\) .*/\1/' | sort | uniq -c | sort -rn | head -n 1 | awk '{print $2}')
awk -v own="$OWNKEY" '
function sec(t,  p) { split(t, p, ":"); return p[1] * 3600 + p[2] * 60 + p[3] }
/Recording vote with master key: / { if (index($0, "master key: " own " ")) { t0 = sec($2); fresh = 1 } next }
/NetworkOPs:NFO Consensus time for #/ { if (fresh) { led = substr($8, 2) - 1; a[led] = t0; if (lo == "" || led < lo) lo = led; if (led > hi) hi = led; fresh = 0 } next }
/LedgerMaster:NFO Advancing accepted ledger to / { if (!($9 in q)) q[$9] = sec($2) }
END { for (l in a) if (l != lo && l != hi && (l in q)) printf "%.0f\n", (q[l] - a[l]) * 1e9 }' "$LOG" | sort -n > quorum_ns.txt
N=$(wc -l < quorum_ns.txt | tr -d ' ')
if [ "$N" -eq 0 ]; then MED=none
elif [ $((N % 2)) -eq 1 ]; then MED=$(sed -n "$(((N + 1) / 2))p" quorum_ns.txt)
else A=$(sed -n "$((N / 2))p" quorum_ns.txt); B=$(sed -n "$((N / 2 + 1))p" quorum_ns.txt); MED=$(((A + B) / 2)); fi
echo "  awk: rounds=$N median_ns=$MED min_ns=$(head -n 1 quorum_ns.txt) max_ns=$(tail -n 1 quorum_ns.txt)"
python3 -c '
import json; q = json.load(open("result.json"))["quorum"]["latency_ns"]
print("  tool: rounds=%d median_ns=%d min_ns=%d max_ns=%d" % (q["n"], q["median"], q["min"], q["max"]))'
rm -f quorum_ns.txt
AFTER=$(state); echo "container after:  $AFTER"
[ "$BEFORE" = "$AFTER" ] && echo "container unchanged: yes" || echo "container unchanged: NO"
