#!/usr/bin/env bash
# crosscheck.sh SNAPSHOT RESULT
# Independent check of netstack_audit.py without Python. jq only unpacks the raw counter text
# from the snapshot and reads the tool's numbers from result.json; awk finds the counters in
# the raw text and does every calculation again. Exit 0 if every line is MATCH, 1 otherwise.
set -u
SNAP="$1"; RES="$2"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
bad=0; n=0
for i in 0 1; do
  for k in netstat snmp sockstat softnet_stat uptime conntrack_count conntrack_max; do
    jq -r ".samples[$i].$k // empty" "$SNAP" > "$T/$k.$i"
  done
done
for ns in $(jq -r '.samples[1].netns // {} | keys[]' "$SNAP"); do
  for i in 0 1; do for k in netstat snmp; do
    jq -r --arg n "$ns" ".samples[$i].netns[\$n].$k // empty" "$SNAP" > "$T/$ns.$k.$i"
  done; done
done
jq -r '.sysctl.tcp_mem // empty' "$SNAP" > "$T/tcp_mem"
jq -r '.sysctl.tcp_max_orphans // empty' "$SNAP" > "$T/tcp_max_orphans"

NSF=""      # file prefix: empty for the host, "<label>." for an extra namespace
MP=".metrics" # where that namespace's numbers are in result.json
ctr() { # sample group name : value of one counter from the 'names line / values line' format
  local f=${NSF}snmp; [ "$2" = TcpExt ] && f=${NSF}netstat
  awk -v g="$2:" -v n="$3" '$1==g { if (!h) { for (i=2;i<=NF;i++) if ($i==n) c=i; h=1 } else { if (c) print $c; exit } }' "$T/$f.$1"
}
soft() { # sample column : sum of one hex column of softnet_stat over all CPUs
  awk -v col="$2" 'function hex(s,  i,v,d){ v=0; s=tolower(s); for(i=1;i<=length(s);i++){ d=index("0123456789abcdef",substr(s,i,1))-1; v=v*16+d } return v }
       { t+=hex($col) } END { if (NR) printf "%d\n", t }' "$T/softnet_stat.$1"
}
sock() { awk -v k="$1" '$1=="TCP:" { for (i=2;i<NF;i+=2) if ($i==k) print $(i+1) }' "$T/sockstat.1"; }
calc() { awk "BEGIN { printf \"%.9f\n\", $1 }" 2>/dev/null; }
cmp() { # label, awk value, tool value (6 decimals in result.json, so 0.000001 is the tolerance)
  n=$((n+1))
  if awk -v a="$2" -v b="$3" 'BEGIN { exit !(a!="" && b!="" && b!="null" && (a-b<0.000001) && (b-a<0.000001)) }'; then
    printf 'MATCH    %-44s awk=%s tool=%s\n' "$1" "$2" "$3"
  else printf 'MISMATCH %-44s awk=%s tool=%s\n' "$1" "$2" "$3"; bad=$((bad+1)); fi
}
tool() { jq -r "$1" "$RES"; }

SECS=$(calc "$(jq -r '.samples[1].monotonic_s' "$SNAP") - $(jq -r '.samples[0].monotonic_s' "$SNAP")")
UP=$(awk '{print $1}' "$T/uptime.1")
echo "## awk recomputation from $SNAP (interval $SECS s, uptime $UP s)"
cmp interval_monotonic_s "$SECS" "$(tool .metrics.interval_monotonic_s)"

sumrate() { # label, metric prefix, group, counters...
  local lab="$1" pre="$2" grp="$3" tot=0 a b; shift 3
  for c in "$@"; do a=$(ctr 0 "$grp" "$c"); b=$(ctr 1 "$grp" "$c"); [ -n "$a" ] && [ -n "$b" ] && tot=$((tot+b-a)); done
  cmp "$lab ${pre}_sum_delta" "$tot" "$(tool "$MP.${pre}_sum_delta")"
  cmp "$lab ${pre}_per_min" "$(calc "$tot*60/$SECS")" "$(tool "$MP.${pre}_per_min")"
}
SEGS=0
namespace() { # label : the TCP / UDP / IP numbers of one namespace
  local lab="$1" O1 O2 R1 R2 I1 I2 L1 L2
  O1=$(ctr 0 Tcp OutSegs); O2=$(ctr 1 Tcp OutSegs); R1=$(ctr 0 Tcp RetransSegs); R2=$(ctr 1 Tcp RetransSegs)
  I1=$(ctr 0 Tcp InSegs); I2=$(ctr 1 Tcp InSegs); SEGS=$((SEGS+O2-O1+I2-I1))
  cmp "$lab tcp_out_segs_delta" "$((O2-O1))" "$(tool $MP.tcp_out_segs_delta)"
  cmp "$lab tcp_retrans_segs_delta" "$((R2-R1))" "$(tool $MP.tcp_retrans_segs_delta)"
  if [ "$((O2-O1))" -gt 0 ]; then
    cmp "$lab tcp_retrans_pct_interval" "$(calc "($R2-$R1)*100/($O2-$O1)")" "$(tool $MP.tcp_retrans_pct_interval)"
  fi
  cmp "$lab tcp_retrans_pct_boot" "$(calc "$R2*100/$O2")" "$(tool $MP.tcp_retrans_pct_boot)"
  L1=$(ctr 0 TcpExt ListenDrops); L2=$(ctr 1 TcpExt ListenDrops)
  cmp "$lab listen_drops_per_min" "$(calc "($L2-$L1)*60/$SECS")" "$(tool $MP.listen_drops_per_min)"
  cmp "$lab listen_drops_per_day_boot" "$(calc "$L2*86400/$UP")" "$(tool $MP.listen_drops_per_day_boot)"
  sumrate "$lab" tcp_queue TcpExt TCPBacklogDrop TCPRcvQDrop RcvPruned TCPReqQFullDrop
  sumrate "$lab" tcp_in Tcp InErrs InCsumErrors
  sumrate "$lab" udp Udp InErrors RcvbufErrors SndbufErrors InCsumErrors
  sumrate "$lab" ip Ip InDiscards OutDiscards InHdrErrors OutNoRoutes
}
namespace host
for ns in $(jq -r '.namespaces // {} | keys[]' "$RES"); do
  NSF="$ns."; MP=".namespaces.$ns.metrics"; namespace "$ns"
done
NSF=""; MP=".metrics"

cmp softnet_dropped_per_min "$(calc "($(soft 1 2)-$(soft 0 2))*60/$SECS")" "$(tool .metrics.softnet_dropped_per_min)"
cmp softnet_time_squeeze_delta "$(( $(soft 1 3) - $(soft 0 3) ))" "$(tool .metrics.softnet_time_squeeze_delta)"
cmp softnet_time_squeeze_per_min "$(calc "($(soft 1 3)-$(soft 0 3))*60/$SECS")" "$(tool .metrics.softnet_time_squeeze_per_min)"

C=$(cat "$T/conntrack_count.0" "$T/conntrack_count.1" | awk 'NR==1||$1>m {m=$1} END {print m}')
cmp conntrack_pct "$(calc "$C*100/$(cat "$T/conntrack_max.1")")" "$(tool .metrics.conntrack_pct)"
cmp tcp_mem_pct_of_pressure "$(calc "$(sock mem)*100/$(awk '{print $2}' "$T/tcp_mem")")" "$(tool .metrics.tcp_mem_pct_of_pressure)"
cmp tcp_orphans_pct_of_max "$(calc "$(sock orphan)*100/$(cat "$T/tcp_max_orphans")")" "$(tool .metrics.tcp_orphans_pct_of_max)"

PHYS=0
for nic in $(jq -r '.interfaces | to_entries[] | select(.value.graded) | .key' "$RES"); do
  st() { jq -r --arg n "$nic" ".samples[$1].interfaces[\$n].statistics | $2" "$SNAP"; }
  P1=$(st 0 '.rx_packets+.tx_packets'); P2=$(st 1 '.rx_packets+.tx_packets')
  E1=$(st 0 '.rx_errors+.tx_errors');   E2=$(st 1 '.rx_errors+.tx_errors')
  D1=$(st 0 '.rx_dropped+.tx_dropped'); D2=$(st 1 '.rx_dropped+.tx_dropped')
  iv() { jq -r --arg n "$nic" ".interfaces[\$n].$1" "$RES"; }
  cmp "$nic packets_delta" "$((P2-P1))" "$(iv packets_delta)"
  [ "$(jq -r --arg n "$nic" '.samples[1].interfaces[$n].kind' "$SNAP")" = physical ] && PHYS=$((PHYS+P2-P1))
  if [ "$((P2-P1))" -gt 0 ]; then
    cmp "$nic error_pct_interval" "$(calc "($E2-$E1)*100/($P2-$P1)")" "$(iv error_pct_interval)"
    cmp "$nic drop_pct_interval" "$(calc "($D2-$D1)*100/($P2-$P1)")" "$(iv drop_pct_interval)"
  fi
  if [ "$P2" -gt 0 ]; then
    cmp "$nic error_pct_boot" "$(calc "$E2*100/$P2")" "$(iv error_pct_boot)"
    cmp "$nic drop_pct_boot" "$(calc "$D2*100/$P2")" "$(iv drop_pct_boot)"
  fi
done
cmp scope_tcp_segments_delta "$SEGS" "$(tool .metrics.scope_tcp_segments_delta)"
if [ "$PHYS" -gt 0 ]; then cmp scope_tcp_share_pct "$(calc "$SEGS*100/$PHYS")" "$(tool .metrics.scope_tcp_share_pct)"; fi
echo "crosscheck: $((n-bad)) MATCH, $bad MISMATCH, of $n"
[ "$bad" -eq 0 ]
