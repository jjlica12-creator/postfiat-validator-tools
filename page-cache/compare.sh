#!/bin/bash
# Compare pagecache.py with the awk recount on one collect.txt, figure by figure.
# Use: bash compare.sh collect.txt     Exit 0 when every figure matches.
# TOOL_DIR=<dir> takes pagecache.py from <dir> (used by the self-test).
set -u
D=$(cd "$(dirname "$0")" && pwd); F=$1
T=$(python3 "${TOOL_DIR:-$D}/pagecache.py" "$F"); A=$(awk -f "$D/recount.awk" "$F")
pick() { printf '%s\n' "$T" | awk -v p="$1" -v k="$2" '$1==p{for(i=2;i<=NF;i++){n=index($i,"=");if(substr($i,1,n-1)==k){print substr($i,n+1);exit}}}'; }
sel() { printf '%s\n' "$T" | awk -v p="$1" -v s="$2" -v k="$3" '$1==p&&$2==s{for(i=3;i<=NF;i++){n=index($i,"=");if(substr($i,1,n-1)==k){print substr($i,n+1);exit}}}'; }
tool() { # figure name -> value in the tool's output
  local a=${1%%.*} b=${1#*.}
  case "$a" in
    samples|elapsed_s|ledgers) pick window "$a";;
    x_lines) printf '%s\n' "$T" | grep -c '^check residency_read value=[1-9]' | sed 's/^1$/nonzero/;s/^0$/0/';;
    held|listed|cgroup_file|host_file|dirty) sel sum "sample=$b" "$a";;
    cover_lo|cover_hi|node_of_host) sel sum "sample=$b" "${a}_pct";;
    role_first) sel role "role=$b" pages_first;;
    role_last) sel role "role=$b" pages_last;;
    role_share_last) sel role "role=$b" share_last_pct;;
    file_pct_last) sel file "id=$b" pct_last;;
    store_cached|recent_evictions|dirty_backlog) sel check "$a" value;;
    refault_pages) sel check refault_rate pages;;
    reconcile_out) sel check reconcile value;;
  esac; }
bad=0; n=0
while IFS= read -r line; do
  key=${line% *}; av=${line##* }; tv=$(tool "$key"); n=$((n+1))
  [ "$key" = x_lines ] && [ "$av" != 0 ] && av=nonzero
  if [ -n "$tv" ] && [ -n "$av" ] && [ "$tv" = "$av" ]; then echo "MATCH    $key tool=$tv awk=$av"
  else echo "MISMATCH $key tool=${tv:-<none>} awk=${av:-<none>}"; bad=$((bad+1)); fi
done < <(printf '%s\n' "$A")
echo "figures=$n mismatches=$bad"
[ "$bad" -eq 0 ] && [ "$n" -ge 25 ]
