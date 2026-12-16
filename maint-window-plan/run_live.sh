#!/usr/bin/env bash
# One read-only planning run with a full transcript.
# usage: PF_MASTER_KEY=<master public key> bash run_live.sh OUTDIR [CONTAINER] [OUTAGE_SECONDS]
# Reads only: docker inspect, server_info, the reboot flag, public VHS and scoring APIs.
set -u
OUT=${1:?output dir}; C=${2:-postfiatd}; N=${3:-300}
HERE=$(cd "$(dirname "$0")" && pwd)
run() { printf '$'; printf ' %q' "$@"; echo; "$@"; local rc=$?; echo "exit=$rc"; return $rc; }
FMT='started={{.State.StartedAt}} restarts={{.RestartCount}} pid={{.State.Pid}} status={{.State.Status}}'
mkdir -p "$OUT/snapshot" "$OUT/whatif900"
echo "== maint-window-plan live run (read-only) =="
run date -u
run python3 "$HERE/maint_window_plan.py" --version
echo "== 1. container state before =="
echo "\$ sudo docker inspect -f '$FMT' $C > before.txt"
sudo docker inspect -f "$FMT" "$C" > "$OUT/before.txt"; echo "exit=$?"; cat "$OUT/before.txt"
echo "== 2. raw sources (reboot flag) =="
run ls -l /var/run/reboot-required /var/run/reboot-required.pkgs
run sort -u /var/run/reboot-required.pkgs
echo "== 3. collect (two server_info samples 120 s apart, VHS, scoring rounds) =="
run python3 "$HERE/maint_window_plan.py" collect "$OUT/snapshot" --sample-seconds 120 \
  --rpc-cmd "sudo docker exec $C curl -s localhost:5005 -d '{\"method\":\"server_info\"}'"
echo "== 4. snapshot files: the raw inputs behind every reported value =="
for f in meta server_info_1 server_info_2 vhs rounds reboot; do run jq -c . "$OUT/snapshot/$f.json"; done
NOW=$(date +%s)
echo "== 4b. raw VHS index against the node, read now with curl (independent of the tool) =="
if [ -n "${PF_MASTER_KEY:-}" ]; then
  echo "\$ curl -s \$VHS/v1/network/validator/<key> | jq -c '{current_index, agreement_24h, agreement_30day}'"
  curl -s -m 15 "https://vhs.testnet.postfiat.org/v1/network/validator/$PF_MASTER_KEY" | jq -c '{current_index, agreement_24h, agreement_30day}'
  echo "\$ sudo docker exec $C curl -s localhost:5005 -d server_info | jq -c '.result.info | {server_state, peers, validation_quorum, last_close, validated_ledger: {seq: .validated_ledger.seq, age: .validated_ledger.age}}'"
  sudo docker exec "$C" curl -s localhost:5005 -d '{"method":"server_info"}' | jq -c '.result.info | {server_state, peers, validation_quorum, last_close, validated_ledger: {seq: .validated_ledger.seq, age: .validated_ledger.age}}'
fi
echo "== 5. audit: planned outage $N s starting now =="
run python3 "$HERE/maint_window_plan.py" audit "$OUT/snapshot" --outage-seconds "$N" --now "$NOW"
echo "== 6. jq/awk cross-check of every computed number =="
run bash "$HERE/crosscheck.sh" "$OUT/snapshot"
echo "== 7. control: the cross-check must fail on a tampered result (3 values changed) =="
mkdir -p "$OUT/tamper"
jq '.values.expected_missed += 1 | .values.quorum_margin -= 1 | .values.agreement_30day.after = 0.5' \
  "$OUT/snapshot/result.json" > "$OUT/tamper/result.json"
run bash "$HERE/crosscheck.sh" "$OUT/snapshot" "$OUT/tamper"
echo "== 8. what-if: 900 s outage, same snapshot and clock =="
run python3 "$HERE/maint_window_plan.py" audit "$OUT/snapshot" --out "$OUT/whatif900" --outage-seconds 900 --now "$NOW"
run bash "$HERE/crosscheck.sh" "$OUT/snapshot" "$OUT/whatif900"
echo "== 9. container state after, and comparison =="
echo "\$ sudo docker inspect -f '$FMT' $C > after.txt"
sudo docker inspect -f "$FMT" "$C" > "$OUT/after.txt"; echo "exit=$?"; cat "$OUT/after.txt"
run diff -u "$OUT/before.txt" "$OUT/after.txt"
run sha256sum "$OUT/before.txt" "$OUT/after.txt"
echo "== 10. hashes =="
( cd "$OUT" && run sha256sum snapshot/*.json snapshot/result.txt whatif900/result.json whatif900/result.txt )
( cd "$HERE" && run sha256sum maint_window_plan.py crosscheck.sh run_live.sh mutants.py make_cases.py fixtures/cases.json )
run date -u
