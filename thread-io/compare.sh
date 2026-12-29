#!/bin/bash
# Compare threadio.py with the awk recount on one collect.txt, figure by figure.
# Use: bash compare.sh collect.txt     Exit 0 when every figure matches.
# TOOL_DIR=<dir> takes threadio.py from <dir> (used by the self-test).
set -u
D=$(cd "$(dirname "$0")" && pwd); F=$1
T=$(python3 "${TOOL_DIR:-$D}/threadio.py" "$F"); A=$(awk -f "$D/recount.awk" "$F")
pick() { printf '%s\n' "$T" | awk -v p="$1" -v k="$2" '$1==p{for(i=2;i<=NF;i++){split($i,a,"=");if(a[1]==k){print a[2];exit}}}'; }
thr() { printf '%s\n' "$T" | awk -v a="tid=${1%/*}" -v b="start=${1#*/}" -v k="$2" '$1=="thread"&&$2==a&&$3==b{for(i=4;i<=NF;i++){split($i,x,"=");if(x[1]==k){print x[2];exit}}}'; }
tool() { # figure name -> value in the tool's output
  case "$1" in
    samples|elapsed_s|ledgers|max_threads) pick window "$1";;
    process.*) pick process "${1#process.}";;
    attributed.*) pick threads "${1#attributed.}";;
    exited_lo.*) pick since_exited_lo "${1#exited_lo.}";;
    exited_hi.*) pick since_exited_hi "${1#exited_hi.}";;
    growth_lo.*) pick exited_growth_lo "${1#growth_lo.}";;
    growth_hi.*) pick exited_growth_hi "${1#growth_hi.}";;
    persistent|born|exited|transient|gone_lines) pick lifecycle "$1";;
    write\ *) thr "${1#write }" write_bytes;;
    wchar\ *) thr "${1#wchar }" wchar;;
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
[ "$bad" -eq 0 ] && [ "$n" -ge 41 ]
