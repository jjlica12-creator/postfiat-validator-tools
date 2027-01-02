#!/bin/bash
# Compare sockcensus.py with the awk recount on one collect.txt, figure by figure.
# Use: bash compare.sh collect.txt     Exit 0 when every figure matches, 1 on a
# mismatch, 2 when the run is incomplete and nothing was compared.
set -u
D=$(cd "$(dirname "$0")" && pwd); F=$1
# The recount is defined for complete runs only: with an input missing the tool
# leaves figures out, and a recount could only guess which.
if grep -q '^x ' "$F" || ! grep -q '^@end' "$F"; then echo "skipped: the run has missing inputs or no end line"; exit 2; fi
T=$(python3 "$D/sockcensus.py" "$F"); A=$(awk -f "$D/recount.awk" "$F")
tool() { # figure name (line.key or line[selector].key) -> value in the tool's output
  local fig=$1 line sel= key
  key=${fig##*.}; line=${fig%.*}
  case $line in *\[*\]) sel=${line#*[}; sel=${sel%]}; line=${line%%[*};; esac
  printf '%s\n' "$T" | awk -v p="$line" -v s="$sel" -v k="$key" '
    $1 == p { hit = (s == ""); for (i = 2; i <= NF; i++) if ($i == s) hit = 1
      if (hit) for (i = 2; i <= NF; i++) { split($i, a, "="); if (a[1] == k) { print a[2]; exit } } }'
}
bad=0; n=0
while IFS= read -r row; do
  fig=${row% *}; av=${row##* }; tv=$(tool "$fig"); n=$((n+1))
  if [ -n "$tv" ] && [ -n "$av" ] && [ "$tv" = "$av" ]; then echo "MATCH    $fig tool=$tv awk=$av"
  else echo "MISMATCH $fig tool=${tv:-<none>} awk=${av:-<none>}"; bad=$((bad+1)); fi
done < <(printf '%s\n' "$A")
echo "figures=$n mismatches=$bad"
[ "$bad" -eq 0 ] && [ "$n" -ge 30 ]
