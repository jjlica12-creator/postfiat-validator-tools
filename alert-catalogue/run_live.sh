#!/usr/bin/env bash
# run_live.sh [RUN_DIR] - one read-only evaluation of the alert catalogue on this validator host,
# with every command echoed. Needs python3 and jq, and sudo for `docker exec` / `docker inspect`.
# Settings: CONTAINER (default postfiatd), RPC_PORT (default 5005), DISK_PATH (default /).
set -u
cd "$(dirname "$0")"
RUN="${1:-run-$(date -u +%Y%m%dT%H%M%SZ)}"
CONTAINER="${CONTAINER:-postfiatd}"
LIVE_EXEC="sudo docker exec -i $CONTAINER curl -s -m 10 localhost:${RPC_PORT:-5005} -d @-"
mkdir -p "$RUN"
run() { printf '$'; printf ' %q' "$@"; echo; "$@"; echo "exit=$?"; }
INSPECT='{{.State.Status}} started={{.State.StartedAt}} restarts={{.RestartCount}}'

run date -u
run python3 -V
run sha256sum alertcat.py rules.json CATALOGUE.md run_live.sh
echo "## before"
run sudo docker inspect -f "$INSPECT" "$CONTAINER" | tee "$RUN/before.txt"
echo "## catalogue and rules agree"
run python3 alertcat.py render --check
echo "## collect: 4 read-only admin RPC calls, /proc/meminfo, statvfs, one public VHS GET"
run python3 alertcat.py collect --live-exec "$LIVE_EXEC" --disk-path "${DISK_PATH:-/}" --out "$RUN/snapshot.json"
echo "## evaluate every rule on the snapshot (exit 0 = nothing firing, 1 = firing, 3 = unknown only)"
run python3 alertcat.py eval --snapshot "$RUN/snapshot.json" --out "$RUN/result.json"
echo "## the same evaluation again: the result must be the same bytes"
python3 alertcat.py eval --snapshot "$RUN/snapshot.json" --out "$RUN/result_again.json" > /dev/null
run cmp "$RUN/result.json" "$RUN/result_again.json"
rm -f "$RUN/result_again.json"
echo "## findings written from the result file"
run python3 alertcat.py report --result "$RUN/result.json" --out "$RUN/FINDINGS.md"
echo "## cross-check: the same facts read without this tool, taken a few seconds later"
echo '$ server_info through jq'
sudo docker exec "$CONTAINER" curl -s -m 10 "localhost:${RPC_PORT:-5005}" -d '{"method":"server_info"}' \
  | jq -c '.result.info | {build_version, server_state, peers, validation_quorum, proposers: .last_close.proposers, list_status: .validator_list.status, list_expiration: .validator_list.expiration, amendment_blocked, complete_ledgers_ranges: (.complete_ledgers | split(",") | length)}'
echo '$ the snapshot, same fields'
jq -c '.server_info | {build_version, server_state, peers, validation_quorum, proposers: .last_close.proposers, list_status: .validator_list.status, list_expiration: .validator_list.expiration, amendment_blocked, complete_ledgers_ranges: (.complete_ledgers | split(",") | length)}' "$RUN/snapshot.json"
echo '$ trusted validators through jq, then the snapshot'
sudo docker exec "$CONTAINER" curl -s -m 10 "localhost:${RPC_PORT:-5005}" -d '{"method":"validators"}' | jq -c '{trusted_count: (.result.trusted_validator_keys | length)}'
jq -c '{trusted_count: .validators.trusted_count}' "$RUN/snapshot.json"
echo '$ amendments not enabled, and those unsupported with a majority, through jq, then the snapshot'
sudo docker exec "$CONTAINER" curl -s -m 10 "localhost:${RPC_PORT:-5005}" -d '{"method":"feature"}' \
  | jq -c '[.result.features[] | select(.enabled == false)] | {pending: length, unsupported_majority: ([.[] | select(.supported == false and .count >= .threshold)] | length)}'
jq -c '{pending: (.feature.pending | length), unsupported_majority: ([.feature.pending[] | select(.supported == false and .count >= .threshold)] | length)}' "$RUN/snapshot.json"
echo '$ memory totals from /proc/meminfo (kB), then the snapshot'
grep -e '^MemTotal' -e '^SwapTotal' /proc/meminfo | tr -s ' ' | tr '\n' ' '; echo
jq -c '.host.mem | {MemTotal_kB, SwapTotal_kB}' "$RUN/snapshot.json"
echo '$ disk size in bytes from df, then the snapshot'
df -B1 --output=size "${DISK_PATH:-/}" | tail -n 1 | tr -d ' '
jq -c '.host.disk.total_bytes' "$RUN/snapshot.json"
echo "## control on the live snapshot: with low_peers set to fire below 1000 peers it must fire, alone, and exit 1"
echo '{"rules": {"low_peers": {"threshold": 1000}}}' > "$RUN/control_config.json"
python3 alertcat.py eval --snapshot "$RUN/snapshot.json" --config "$RUN/control_config.json" | grep -E '^(FIRING|TOTAL)'
echo "exit=${PIPESTATUS[0]}"
rm -f "$RUN/control_config.json"
echo "## key / address / host name scan of everything the run wrote (each count must be 0; grep exits 1 when it counts 0 lines)"
run bash -c "cat '$RUN'/*.json '$RUN'/FINDINGS.md | grep -cE 'n[1-9A-HJ-NP-Za-km-z]{40,}'"
run bash -c "cat '$RUN'/*.json '$RUN'/FINDINGS.md | grep -cE '([0-9]{1,3}\.){3}[0-9]{1,3}'"
run bash -c "cat '$RUN'/*.json '$RUN'/FINDINGS.md | grep -c \"\$(hostname)\""
echo "## hashes of what the run wrote"
run bash -c "cd '$RUN' && sha256sum snapshot.json result.json FINDINGS.md"
echo "## after"
run sudo docker inspect -f "$INSPECT" "$CONTAINER" | tee "$RUN/after.txt"
run cmp "$RUN/before.txt" "$RUN/after.txt"
