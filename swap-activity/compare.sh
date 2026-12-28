#!/bin/bash
# Compare swapwatch.py with the awk recount on one collect.txt, figure by figure.
# Use: bash compare.sh collect.txt     Exit 0 when every figure matches.
set -u
D=$(cd "$(dirname "$0")" && pwd); F=$1
T=$(python3 "$D/swapwatch.py" "$F"); A=$(awk -f "$D/recount.awk" "$F")
tool() { # figure name -> value from the tool's output
  case "$1" in
    samples|elapsed_s|ledgers|s_per_ledger) printf '%s\n' "$T" | awk -v k="$1" '$1=="window"{for(i=2;i<=NF;i++){split($i,a,"=");if(a[1]==k)print a[2]}}';;
    delta\ *) printf '%s\n' "$T" | awk -v k="${1#delta }" '$1=="counter"&&$2==k{print $5}';;
    rows_W|rows_B|intervals_swapin_nonzero) printf '%s\n' "$T" | awk -v k="$1" '$1=="history"{for(i=2;i<=NF;i++){split($i,a,"=");if(a[1]==k)print a[2]}}';;
    *) printf '%s\n' "$T" | awk -v k="$1" '$1=="check"&&$2==k{sub("value=","",$3);print $3}';;
  esac; }
bad=0; n=0
while IFS= read -r line; do
  key=${line% *}; av=${line##* }; tv=$(tool "$key"); n=$((n+1))
  if [ -n "$tv" ] && [ -n "$av" ] && [ "$tv" = "$av" ]; then echo "MATCH    $key tool=$tv awk=$av"
  else echo "MISMATCH $key tool=${tv:-<none>} awk=${av:-<none>}"; bad=$((bad+1)); fi
done <<EOF
$A
EOF
echo "figures=$n mismatches=$bad"
[ "$bad" -eq 0 ] && [ "$n" -eq 26 ]
