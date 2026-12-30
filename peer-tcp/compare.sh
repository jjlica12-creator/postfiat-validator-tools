#!/bin/bash
# Compare peertcp.py with the awk recount on one collect.txt, figure by figure.
# Use: bash compare.sh collect.txt     Exit 0 when every figure matches.
# TOOL_DIR=<dir> takes peertcp.py from <dir> (used by the self-test).
set -u
D=$(cd "$(dirname "$0")" && pwd); F=$1
T=$(python3 "${TOOL_DIR:-$D}/peertcp.py" "$F"); A=$(awk -f "$D/recount.awk" "$F")
pick() { printf '%s\n' "$T" | awk -v p="$1" -v k="$2" '$1==p{for(i=2;i<=NF;i++){split($i,a,"=");if(a[1]==k){print a[2];exit}}}'; }
sel() { printf '%s\n' "$T" | awk -v p="$1" -v s="$2" -v k="$3" '$1==p&&$2==s{for(i=3;i<=NF;i++){split($i,a,"=");if(a[1]==k){print a[2];exit}}}'; }
tool() { # figure name -> value in the tool's output
  case "$1" in
    samples|elapsed_s|ledgers) pick window "$1";;
    conns_peer) pick conns peer;;
    stable|opened|closed) pick conns "$1";;
    tx_bytes|rx_bytes|retrans_bytes|retrans_pct|tx_per_ledger|rx_per_ledger) pick total "$1";;
    in.tx) sel direction dir=in tx_bytes;; in.rx) sel direction dir=in rx_bytes;;
    out.tx) sel direction dir=out tx_bytes;; out.rx) sel direction dir=out rx_bytes;;
    conn.tx\ *) sel conn "id=${1#conn.tx }" tx_bytes;;
    conn.rx\ *) sel conn "id=${1#conn.rx }" rx_bytes;;
    conn.retrans_pct\ *) sel conn "id=${1#conn.retrans_pct }" retrans_pct;;
    conn.lastrcv\ *) sel conn "id=${1#conn.lastrcv }" lastrcv_max_ms;;
    out_segs|retrans_segs|conn_segs_out|conn_retrans_segs|coverage_pct) pick namespace "$1";;
    iface.tx\ *) sel interface "name=${1#iface.tx }" tx_bytes;;
    iface.rx\ *) sel interface "name=${1#iface.rx }" rx_bytes;;
    silence_max) sel check silence value;;
    rwnd_max_pct) sel check peer_window value;;
    sndbuf_max_pct) sel check send_buffer value;;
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
