#!/usr/bin/env bash
# crosscheck.sh SNAPSHOT_DIR RESULT_JSON
# Recomputes the numbers of oom_precheck.py from the raw snapshot files with awk and
# compares them with result.json (read with jq). Independent of the Python code.
# Exit 0 = every value matches, 1 = at least one MISMATCH.
set -u
D="$1"; R="$2"; bad=0
cmp_val() { # name, value from raw files, value from result.json
  if [ "$2" = "$3" ]; then echo "MATCH     $1 raw=$2 result=$3"; else echo "MISMATCH  $1 raw=$2 result=$3"; bad=1; fi
}
kb() { awk -v k="$1:" '$1==k {print $2}' "$2"; }
total=$(kb MemTotal "$D/meminfo"); avail=$(kb MemAvailable "$D/meminfo")
st=$(kb SwapTotal "$D/meminfo"); sf=$(kb SwapFree "$D/meminfo"); rss=$(kb VmRSS "$D/proc_status")
cmp_val C01.available_pct "$(awk -v a="$avail" -v t="$total" 'BEGIN {printf "%.2f", 100*a/t}')" \
  "$(jq -r '.checks[] | select(.id=="C01") | .values.available_pct | . * 100 | round / 100 | tostring' "$R" | awk '{printf "%.2f", $1}')"
cmp_val C01.mem_available_kb "$avail" "$(jq -r '.checks[] | select(.id=="C01") | .values.mem_available_kb' "$R")"
cmp_val C02.swap_used_kb "$((st - sf))" "$(jq -r '.checks[] | select(.id=="C02") | .values.swap_used_kb' "$R")"
cmp_val C02.used_pct "$(awk -v s="$st" -v f="$sf" 'BEGIN {printf "%.2f", 100*(s-f)/s}')" \
  "$(jq -r '.checks[] | select(.id=="C02") | .values.used_pct' "$R" | awk '{printf "%.2f", $1}')"
cmp_val C03.some_avg60 "$(awk '$1=="some" {for (i=2;i<=NF;i++) {split($i,a,"="); if (a[1]=="avg60") printf "%.2f", a[2]}}' "$D/pressure_memory")" \
  "$(jq -r '.checks[] | select(.id=="C03") | .values.avg60' "$R" | awk '{printf "%.2f", $1}')"
cmp_val C04.full_avg60 "$(awk '$1=="full" {for (i=2;i<=NF;i++) {split($i,a,"="); if (a[1]=="avg60") printf "%.2f", a[2]}}' "$D/pressure_memory")" \
  "$(jq -r '.checks[] | select(.id=="C04") | .values.avg60' "$R" | awk '{printf "%.2f", $1}')"
cmp_val C05.oom_kill_since_boot "$(awk '$1=="oom_kill" {print $2}' "$D/vmstat")" \
  "$(jq -r '.checks[] | select(.id=="C05") | .values.oom_kill_since_boot' "$R")"
cmp_val C06.cgroup_oom_kill "$(awk '$1=="oom_kill" {print $2}' "$D/cgroup_memory_events")" \
  "$(jq -r '.checks[] | select(.id=="C06") | .values.cgroup_oom_kill' "$R")"
cmp_val C06.docker_oom_killed "$(cut -d'|' -f4 "$D/docker_state.txt")" \
  "$(jq -r '.checks[] | select(.id=="C06") | .values.docker_oom_killed' "$R")"
cmp_val C07.rss_kb "$rss" "$(jq -r '.checks[] | select(.id=="C07") | .values.rss_kb' "$R")"
cmp_val C07.rss_pct_of_ram "$(awk -v a="$rss" -v t="$total" 'BEGIN {printf "%.2f", 100*a/t}')" \
  "$(jq -r '.checks[] | select(.id=="C07") | .values.rss_pct_of_ram' "$R" | awk '{printf "%.2f", $1}')"
cmp_val C08.started_at "$(cut -d'|' -f2 "$D/docker_state.txt")" "$(jq -r '.checks[] | select(.id=="C08") | .values.started_at' "$R")"
cmp_val C08.restart_count "$(cut -d'|' -f3 "$D/docker_state.txt")" "$(jq -r '.checks[] | select(.id=="C08") | .values.restart_count' "$R")"
cmp_val C09.server_state "$(jq -r .server_state "$D/server_state.json")" "$(jq -r '.checks[] | select(.id=="C09") | .values.server_state' "$R")"
if [ "$bad" = 0 ]; then echo "crosscheck: all values MATCH"; else echo "crosscheck: MISMATCH found"; fi
exit "$bad"
