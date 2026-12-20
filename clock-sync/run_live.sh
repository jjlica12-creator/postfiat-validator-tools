#!/usr/bin/env bash
# run_live.sh [RUN_DIR] - one read-only clock check of this validator host, every command echoed.
# Needs python3, jq and chronyc, and sudo for `docker exec` / `docker inspect`.
# Settings: CONTAINER (default postfiatd), RPC_PORT (default 5005).
set -u
cd "$(dirname "$0")"
RUN="${1:-run-$(date -u +%Y%m%dT%H%M%SZ)}"
CONTAINER="${CONTAINER:-postfiatd}"
PORT="${RPC_PORT:-5005}"
LIVE_EXEC="sudo docker exec -i $CONTAINER curl -s -m 10 localhost:$PORT -d @-"
mkdir -p "$RUN"
run() { printf '$'; printf ' %q' "$@"; echo; "$@"; echo "exit=$?"; }
INSPECT='{{.State.Status}} started={{.State.StartedAt}} restarts={{.RestartCount}}'

run date -u
run python3 -V
run sha256sum clocksync.py thresholds.json runbook.tmpl.md RUNBOOK.md run_live.sh
echo "## before"
run sudo docker inspect -f "$INSPECT" "$CONTAINER" | tee "$RUN/before.txt"
echo '$ node build and state'
sudo docker exec "$CONTAINER" curl -s -m 10 "localhost:$PORT" -d '{"method":"server_info"}' | jq -r '.result.info | "build=\(.build_version) state=\(.server_state) validated_seq=\(.validated_ledger.seq)"'
echo '$ time service state before (active state, and when it entered it)'
systemctl show -p ActiveState -p ActiveEnterTimestamp chrony | tee "$RUN/chrony_before.txt"
echo "## runbook and thresholds agree"
run python3 clocksync.py render --check
echo "## collect: systemctl show, adjtimex (read), timedatectl show, /sys clocksource, chronyc tracking + sources, server_info + 20 ledger headers"
run python3 clocksync.py collect --live-exec "$LIVE_EXEC" --ledgers 20 --out "$RUN/snapshot.json"
echo "## grade the snapshot (exit 0 = all OK, 1 = WARN, 2 = FAIL, 3 = UNKNOWN only)"
python3 clocksync.py grade --snapshot "$RUN/snapshot.json" --out "$RUN/result.json" > "$RUN/grade.txt"; code=$?
echo "\$ python3 clocksync.py grade --snapshot $RUN/snapshot.json --out $RUN/result.json"
cat "$RUN/grade.txt"
echo "exit=$code"
echo "## the same grading again: the result must be the same bytes"
python3 clocksync.py grade --snapshot "$RUN/snapshot.json" --out "$RUN/result_again.json" > /dev/null
run cmp "$RUN/result.json" "$RUN/result_again.json"
rm -f "$RUN/result_again.json"
echo "## cross-check: the same facts read without this tool, a few seconds later"
echo '$ chronyc tracking (reference id and name removed)'
chronyc -n tracking | grep -v '^Reference ID'
echo '$ the snapshot, same fields'
jq -c '.host.chrony.tracking | {stratum, system_offset_s, root_delay_s, root_dispersion_s, leap_status}' "$RUN/snapshot.json"
echo '$ chronyc sources: rows, and rows with a non-zero reach (third and sixth csv fields are name and reach)'
chronyc -c sources | awk -F, '{n++; if ($6 != "0") r++} END {print "rows=" n " reachable=" r}'
jq -r '.host.chrony.sources | "rows=\(length) reachable=\([.[] | select(.reach > 0)] | length)"' "$RUN/snapshot.json"
echo '$ timedatectl show -p NTPSynchronized, then the snapshot'
timedatectl show -p NTPSynchronized
jq -r '"NTPSynchronized=\(.host.timedatectl.NTPSynchronized) kernel_unsync=\(.host.kernel.unsync) adjtimex_return=\(.host.kernel.adjtimex_return) tai=\(.host.kernel.tai)"' "$RUN/snapshot.json"
echo '$ clocksource, then the snapshot'
cat /sys/devices/system/clocksource/clocksource0/current_clocksource
jq -r '.host.clocksource.current' "$RUN/snapshot.json"
echo '$ host clock and container clock, read one after the other (nanoseconds)'
date -u +%FT%T.%N; sudo docker exec "$CONTAINER" date -u +%FT%T.%N
echo '$ snapshot: node time, call sent and received (unix seconds)'
jq -r '.node | "node_time=\(.server_info.time) sent=\(.rpc_sent_epoch) received=\(.rpc_received_epoch)"' "$RUN/snapshot.json"
echo '$ ledger headers in the snapshot: count, sequence range, close-time flags seen, seconds between first and last close'
jq -r '.node.ledgers | "count=\(length) seq=\(map(.seq) | min)..\(map(.seq) | max) flags=\(map(.close_flags) | unique | tostring) resolution=\(map(.close_time_resolution) | unique | tostring) span_s=\((map(.close_time) | max) - (map(.close_time) | min))"' "$RUN/snapshot.json"
echo '$ newest ledger through jq: close_flags and close_time_resolution'
sudo docker exec "$CONTAINER" curl -s -m 10 "localhost:$PORT" -d '{"method":"ledger","params":[{"ledger_index":"validated"}]}' | jq -c '.result.ledger | {close_flags, close_time_resolution}'
echo "## control on the live snapshot: with the offset warn value set to 0 ms it must grade WARN on that rule alone, print row D04, exit 1"
echo '{"rules": {"chrony_abs_offset_ms": {"warn": 0}}}' > "$RUN/control_config.json"
python3 clocksync.py grade --snapshot "$RUN/snapshot.json" --config "$RUN/control_config.json" > "$RUN/control.txt"; code=$?
grep -E '^(WARN|FAIL|UNKNOWN|DECISION|  OPERATOR|TOTAL)' "$RUN/control.txt"
echo "exit=$code"
rm -f "$RUN/control_config.json" "$RUN/control.txt"
echo "## key / address / host name scan of everything the run wrote (each count must be 0; grep exits 1 when it counts 0 lines)"
run bash -c "cat '$RUN'/*.json '$RUN'/grade.txt | grep -cE 'n[1-9A-HJ-NP-Za-km-z]{40,}'"
run bash -c "cat '$RUN'/*.json '$RUN'/grade.txt | grep -cE '([0-9]{1,3}\.){3}[0-9]{1,3}|[0-9a-f]{1,4}(:[0-9a-f]{0,4}){3,}'"
run bash -c "cat '$RUN'/*.json '$RUN'/grade.txt | grep -c \"\$(hostname)\""
echo "## hashes of what the run wrote"
run bash -c "cd '$RUN' && sha256sum snapshot.json result.json grade.txt"
echo "## after"
echo '$ time service state after'
systemctl show -p ActiveState -p ActiveEnterTimestamp chrony | tee "$RUN/chrony_after.txt"
run cmp "$RUN/chrony_before.txt" "$RUN/chrony_after.txt"
run sudo docker inspect -f "$INSPECT" "$CONTAINER" | tee "$RUN/after.txt"
run cmp "$RUN/before.txt" "$RUN/after.txt"
