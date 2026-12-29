#!/bin/bash
# Compare filewrites.py with the awk recount on one collect.txt, figure by figure.
# Use: bash compare.sh collect.txt     Exit 0 when every figure matches.
# TOOL_DIR=<dir> takes filewrites.py from <dir> (used by the self-test).
set -u
D=$(cd "$(dirname "$0")" && pwd); F=$1
T=$(python3 "${TOOL_DIR:-$D}/filewrites.py" "$F"); A=$(awk -f "$D/recount.awk" "$F")
pick() { printf '%s\n' "$T" | awk -v p="$1" -v k="$2" '$1==p{for(i=2;i<=NF;i++){split($i,a,"=");if(a[1]==k){print a[2];exit}}}'; }
fil() { printf '%s\n' "$T" | awk -v a="id=$1" -v k="$2" '$1=="file"&&$2==a{for(i=3;i<=NF;i++){split($i,x,"=");if(x[1]==k){print x[2];exit}}}'; }
knd() { printf '%s\n' "$T" | awk -v a="name=$1" -v k="$2" '$1=="kind"&&$2==a{for(i=3;i<=NF;i++){split($i,x,"=");if(x[1]==k){print x[2];exit}}}'; }
tool() { # figure name -> value in the tool's output
  case "$1" in
    samples|elapsed_s|ledgers) pick window "$1";;
    grown\ *) fil "${1#grown }" grown;;
    shrunk\ *) fil "${1#shrunk }" shrunk;;
    total.*) pick total "${1#total.}";;
    kind.*) k=${1#kind.}; knd "${k%.*}" "${k##*.}";;
    process.*) pick process "${1#process.}";;
    lo.*) pick process_lo "${1#lo.}";;
    hi.*) pick process_hi "${1#hi.}";;
    visible_pct|not_visible) pick reconcile "$1";;
    grown_per_ledger) pick total per_ledger;;
    persistent|opened|closed|transient|replaced_paths|gone_lines) pick lifecycle "$1";;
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
