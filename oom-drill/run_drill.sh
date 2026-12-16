#!/usr/bin/env bash
# run_drill.sh [container]   - the read-only live part of the OOM tabletop drill.
# Echoes every command before its output. Reads only; restarts and changes nothing.
# Output goes to ./run-<UTC time>/ (snapshot, result.txt, result.json, before/after).
# DOCKER="sudo docker" (default) can be set to "docker" if your user is in the docker group.
set -u
C="${1:-postfiatd}"
DOCKER="${DOCKER:-sudo docker}"
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="$PWD/run-$(date -u +%Y%m%dT%H%M%SZ)"
FMT='StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}} Status={{.State.Status}} OOMKilled={{.State.OOMKilled}}'
run() { printf '$'; printf ' %q' "$@"; printf '\n'; "$@"; local rc=$?; echo "exit=$rc"; return 0; }
sh_() { echo "\$ $1"; bash -c "$1"; echo "exit=$?"; }

mkdir -p "$OUT"
run date -u
run python3 --version
sh_ "cd '$HERE' && sha256sum oom_precheck.py crosscheck.sh run_drill.sh fixtures/cases.json"
echo "--- before ---"
sh_ "$DOCKER inspect -f '$FMT' $C | tee '$OUT/before.txt'"
echo "--- self-test on this host ---"
run python3 "$HERE/oom_precheck.py" selftest
echo "--- collect (read-only) ---"
run python3 "$HERE/oom_precheck.py" collect "$OUT/snapshot" --container "$C" --docker "$DOCKER"
echo "--- raw snapshot files ---"
sh_ "cd '$OUT/snapshot' && grep -E '^(MemTotal|MemFree|MemAvailable|SwapTotal|SwapFree):' meminfo"
sh_ "cd '$OUT/snapshot' && cat pressure_memory vmstat cgroup_memory_events cgroup_memory_current cgroup_memory_swap_current cgroup_memory_max proc_status server_state.json"
sh_ "cd '$OUT/snapshot' && cut -d'|' -f1-4 docker_state.txt && grep -v container meta.json"
echo "--- audit ---"
sh_ "python3 '$HERE/oom_precheck.py' audit '$OUT/snapshot' --json '$OUT/result.json' | tee '$OUT/result.txt'; echo audit_exit=\${PIPESTATUS[0]}"
echo "--- cross-check (awk + jq, independent of the Python code) ---"
run bash "$HERE/crosscheck.sh" "$OUT/snapshot" "$OUT/result.json"
echo "--- tamper control: change 2 values in a copy of result.json, the cross-check must report 2 MISMATCH and exit 1 ---"
sh_ "jq '(.checks[] | select(.id==\"C01\") | .values.mem_available_kb) += 1 | (.checks[] | select(.id==\"C05\") | .values.oom_kill_since_boot) = 7' '$OUT/result.json' > '$OUT/tampered.json'"
sh_ "bash '$HERE/crosscheck.sh' '$OUT/snapshot' '$OUT/tampered.json' | grep -E 'MISMATCH|crosscheck:'; echo crosscheck_exit=\${PIPESTATUS[0]}"
echo "--- after ---"
sh_ "$DOCKER inspect -f '$FMT' $C | tee '$OUT/after.txt'"
run diff "$OUT/before.txt" "$OUT/after.txt"
sh_ "cd '$OUT' && rm tampered.json && find . -type f | sort | xargs sha256sum"
run date -u
echo "run directory: $OUT"
