#!/bin/bash
# Compare threadcpu.py with the awk recount on one collect.txt, figure by figure.
# Use: bash compare.sh collect.txt     Exit 0 when every figure matches.
set -u
D=$(cd "$(dirname "$0")" && pwd); F=$1
T=$(python3 "$D/threadcpu.py" "$F"); A=$(awk -f "$D/recount.awk" "$F")
pick() { printf '%s\n' "$T" | awk -v p="$1" -v k="$2" '$1==p{for(i=2;i<=NF;i++){split($i,a,"=");if(a[1]==k){print a[2];exit}}}'; }
tool() { # figure name -> value in the tool's output
  case "$1" in
    samples|elapsed_s|ledgers|max_threads) pick window "$1";;
    process_ticks|attributed_ticks) pick reconcile "$1";;
    user_s|sys_s|run_s|wait_s|slices|vol|invol) pick threads "$1";;
    persistent|born|exited|transient|gone_lines) pick lifecycle "$1";;
    thread\ *) k=${1#thread }; printf '%s\n' "$T" | awk -v a="tid=${k%/*}" -v b="start=${k#*/}" '$1=="thread"&&$2==a&&$3==b{sub("cpu_s=","",$8);print $8}';;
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
[ "$bad" -eq 0 ] && [ "$n" -ge 19 ]
