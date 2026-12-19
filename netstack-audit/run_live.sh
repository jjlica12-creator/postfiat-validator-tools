#!/usr/bin/env bash
# run_live.sh [RUN_DIR] - one read-only run on a validator host, with every command echoed.
# Needs: python3, jq, awk, and sudo for `docker inspect` (container PID, before/after proof) and
# for reading the container's own somaxconn / SYN settings under /proc/PID/root.
# Settings: CONTAINER (default postfiatd), INTERVAL seconds between the two samples (default 60).
set -u
cd "$(dirname "$0")"
RUN="${1:-run-$(date -u +%Y%m%dT%H%M%SZ)}"
CONTAINER="${CONTAINER:-postfiatd}"
INTERVAL="${INTERVAL:-60}"
mkdir -p "$RUN"
run() { printf '$'; printf ' %q' "$@"; echo; "$@"; echo "exit=$?"; }
INSPECT='{{.State.Status}} started={{.State.StartedAt}} restarts={{.RestartCount}}'

run date -u
run python3 -V
run sha256sum netstack_audit.py selftest.py mutants.py crosscheck.sh run_live.sh thresholds.json
echo "## before"
run sudo docker inspect -f "$INSPECT" "$CONTAINER" | tee "$RUN/before.txt"
echo "## self-test and mutants on this host (last lines)"
python3 selftest.py > "$RUN/selftest.txt"; echo "selftest exit=$?"; tail -n 1 "$RUN/selftest.txt"
python3 mutants.py > "$RUN/mutants.txt"; echo "mutants exit=$?"; tail -n 1 "$RUN/mutants.txt"
echo "## collect (reads files under /proc and /sys twice, for the host and the container's namespace; sends nothing)"
PID="$(sudo docker inspect -f '{{.State.Pid}}' "$CONTAINER")"
run sudo python3 netstack_audit.py collect --interval "$INTERVAL" --netns-pid "$PID" --netns-label container --out "$RUN/snapshot.json"
echo "## build"
run python3 netstack_audit.py build --snapshot "$RUN/snapshot.json" --config thresholds.json --out "$RUN/result.json"
echo "## rebuild from the saved snapshot: must give the same bytes"
run python3 netstack_audit.py build --snapshot "$RUN/snapshot.json" --config thresholds.json --out "$RUN/result-rebuild.json" > /dev/null
run cmp "$RUN/result.json" "$RUN/result-rebuild.json"
echo "## independent cross-check (awk recomputation from the raw counter text)"
run bash crosscheck.sh "$RUN/snapshot.json" "$RUN/result.json"
echo "## tamper control: change 3 numbers in a copy of the result; the cross-check must report 3 MISMATCH"
jq '.namespaces.container.metrics.tcp_retrans_pct_interval = 9.5 | .metrics.softnet_time_squeeze_per_min = 77 | .metrics.conntrack_pct = 50' "$RUN/result.json" > "$RUN/result-tampered.json"
bash crosscheck.sh "$RUN/snapshot.json" "$RUN/result-tampered.json" | grep -E '^MISMATCH|^crosscheck'; echo "exit=${PIPESTATUS[0]}"
echo "## address / key / host-name scan of what the run wrote (each count must be 0; grep exits 1 when it counts 0)"
run bash -c "cat '$RUN'/snapshot.json '$RUN'/result.json | grep -cE '([0-9]{1,3}\.){3}[0-9]{1,3}'"
run bash -c "cat '$RUN'/snapshot.json '$RUN'/result.json | grep -cE 'n[1-9A-HJ-NP-Za-km-z]{40,}'"
run bash -c "cat '$RUN'/snapshot.json '$RUN'/result.json | grep -ciF -e \"\$(hostname)\" -e \"\$(hostname -s)\""
run bash -c "cat '$RUN'/snapshot.json '$RUN'/result.json | grep -ciE 'br-[0-9a-f]{6}|veth[0-9a-f]{5}|([0-9a-f]{2}:){5}[0-9a-f]{2}'"
echo "## after"
run sudo docker inspect -f "$INSPECT" "$CONTAINER" | tee "$RUN/after.txt"
run diff "$RUN/before.txt" "$RUN/after.txt"
run sha256sum "$RUN/snapshot.json" "$RUN/result.json"
run date -u
