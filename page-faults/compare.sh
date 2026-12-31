#!/bin/bash
# Compare pagefaults.py with the awk recount on one collect.txt, figure by figure.
# Use: bash compare.sh collect.txt     Exit 0 when every figure matches.
set -u
D=$(cd "$(dirname "$0")" && pwd); F=$1
T=$(python3 "$D/pagefaults.py" "$F"); A=$(awk -f "$D/recount.awk" "$F")
pick() { printf '%s\n' "$T" | awk -v p="$1" -v k="$2" '$1==p{for(i=2;i<=NF;i++){split($i,a,"=");if(a[1]==k){print a[2];exit}}}'; }
sel() { printf '%s\n' "$T" | awk -v p="$1" -v s="$2" -v k="$3" '$1==p{hit=0;for(i=2;i<=NF;i++)if($i==s)hit=1;if(hit)for(i=2;i<=NF;i++){split($i,a,"=");if(a[1]==k){print a[2];exit}}}'; }
thr() { printf '%s\n' "$T" | awk -v t="tid=${1%/*}" -v s="start=${1#*/}" -v k="$2" '$1=="thread"&&$2==t&&$3==s{for(i=4;i<=NF;i++){split($i,a,"=");if(a[1]==k){print a[2];exit}}}'; }
tool() { # figure name -> value in the tool's output
  case "$1" in
    samples|elapsed_s|ledgers) pick window "$1";;
    process.*) pick process "${1#process.}";;
    attributed.*) pick attributed "${1#attributed.}";;
    unattributed) pick attributed unattributed;;
    lifecycle.*) pick lifecycle "${1#lifecycle.}";;
    gone_lines) pick lifecycle gone_lines;;
    thread.faults\ *) thr "${1#thread.faults }" faults;;
    name.faults\ *) sel name "name=${1#name.faults }" faults;;
    name.maj\ *) sel name "name=${1#name.maj }" maj;;
    interval.min\ *) sel interval "i=${1#interval.min }" min;;
    interval.maj\ *) sel interval "i=${1#interval.maj }" maj;;
    exited_min.*) pick exited_min "${1#exited_min.}";;
    exited_maj.*) pick exited_maj "${1#exited_maj.}";;
    cgroup_minus_process) pick reconcile cgroup_minus_process;;
    cgroup.*) pick cgroup "${1#cgroup.}";;
    host.*) pick host "${1#host.}";;
  esac; }
bad=0; n=0
while IFS= read -r line; do
  key=${line% *}; av=${line##* }; tv=$(tool "$key"); n=$((n+1))
  if [ -n "$tv" ] && [ -n "$av" ] && [ "$tv" = "$av" ]; then echo "MATCH    $key tool=$tv awk=$av"
  else echo "MISMATCH $key tool=${tv:-<none>} awk=${av:-<none>}"; bad=$((bad+1)); fi
done < <(printf '%s\n' "$A")
echo "figures=$n mismatches=$bad"
[ "$bad" -eq 0 ] && [ "$n" -ge 25 ]
