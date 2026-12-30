#!/bin/bash
# Compare cpuwait.py with the awk recount on one collect.txt, figure by figure.
# Use: bash compare.sh collect.txt     Exit 0 when every figure matches.
# TOOL_DIR=<dir> takes cpuwait.py from <dir> (used by the self-test).
set -u
D=$(cd "$(dirname "$0")" && pwd); F=$1
T=$(python3 "${TOOL_DIR:-$D}/cpuwait.py" "$F"); A=$(awk -f "$D/recount.awk" "$F")
pick() { printf '%s\n' "$T" | awk -v p="$1" -v k="$2" '$1==p{for(i=2;i<=NF;i++){split($i,a,"=");if(a[1]==k){print a[2];exit}}}'; }
sel() { printf '%s\n' "$T" | awk -v p="$1" -v s="$2" -v k="$3" '$1==p&&$2==s{for(i=3;i<=NF;i++){split($i,a,"=");if(a[1]==k){print a[2];exit}}}'; }
thr() { printf '%s\n' "$T" | awk -v t="tid=${1%/*}" -v s="start=${1#*/}" -v k="$2" '$1=="thread"&&$2==t&&$3==s{for(i=4;i<=NF;i++){split($i,a,"=");if(a[1]==k){print a[2];exit}}}'; }
tool() { # figure name -> value in the tool's output
  case "$1" in
    samples|elapsed_s|ledgers) pick window "$1";;
    process_ticks) pick reconcile process_ticks;;
    run_s|wait_s|wait_pct|window_pct|slices|wait_us_per_slice|vol|invol|invol_pct) pick process "$1";;
    threads_waiting) sel check threads_waiting value;;
    gone_lines) pick lifecycle gone_lines;;
    throttle.*) pick throttle "${1#throttle.}";;
    cgroup_s|other_s) pick reconcile_cgroup "$1";;
    cgroup.*) sel pressure scope=cgroup "${1#cgroup.}";;
    host.*) sel pressure scope=host "${1#host.}";;
    steal_pct|busy_pct) pick host "$1";;
    interval.*) sel interval "i=${1#interval.}" wait_s;;
    thread.wait\ *) thr "${1#thread.wait }" wait_s;;
    thread.run\ *) thr "${1#thread.run }" run_s;;
  esac; }
bad=0; n=0
while IFS= read -r line; do
  key=${line% *}; av=${line##* }; tv=$(tool "$key"); n=$((n+1))
  if [ -n "$tv" ] && [ -n "$av" ] && [ "$tv" = "$av" ]; then echo "MATCH    $key tool=$tv awk=$av"
  else echo "MISMATCH $key tool=${tv:-<none>} awk=${av:-<none>}"; bad=$((bad+1)); fi
done <<EOT
$A
EOT
echo "figures=$n mismatches=$bad"
[ "$bad" -eq 0 ] && [ "$n" -ge 25 ]
