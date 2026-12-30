#!/bin/bash
# peer-tcp collector. Read-only: asks the kernel for the TCP statistics of every
# established connection in the container's network namespace (`ss -Htin`, run
# through nsenter with the network namespace only), reads
# /proc/PID/net/snmp (Tcp line) and /proc/PID/net/dev, and makes one
# unprivileged server_info call per sample for the ledger number.
# Every address is replaced by a label (peer01, self01, ...) before it is
# printed; the address-to-label table lives in this shell's memory only.
# Prints to stdout and writes nothing on the host.
# Use:  ssh HOST 'sudo bash -s 16 60' < host-collect.sh > collect.txt 2> collect.err
# Arguments: samples (16), seconds between samples (60), container name (postfiatd).
# For tests: ROOT=<dir> uses <dir>/ss.<sample>, <dir>/proc and <dir>/seq, and
# PID=<n> instead of docker and nsenter.
set -u; set -f
N=${1:-16}; IV=${2:-60}; C=${3:-postfiatd}; ROOT=${ROOT:-}
MAP=" "; NPEER=0; NSELF=0
ins() { if [ -n "$ROOT" ]; then echo "StartedAt=test RestartCount=0"; else
  docker inspect -f 'StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}}' "$C"; fi; }
led() { if [ -n "$ROOT" ]; then cat "$ROOT/seq" 2>/dev/null; else
  curl -s -m 5 127.0.0.1:5005 -d '{"method":"server_info"}' |
    grep -o '"validated_ledger":{[^}]*}' | grep -o '"seq":[0-9]*' | cut -d: -f2; fi; }
socks() { if [ -n "$ROOT" ]; then cat "$ROOT/ss.$1" 2>/dev/null; else
  nsenter -t "$P" -n ss -Htin state established 2>/dev/null; fi; }
label() { # address, kind (peer|self) -> LAB; the same address always gets the same label
  local a=$1 r
  a=${a#\[::ffff:}; a=${a%\]}      # an IPv4 peer shown in IPv6 form is the same peer
  case "$MAP" in
    *" $a="*) r=${MAP##* "$a"=}; LAB=${r%% *};;
    *) if [ "$2" = peer ]; then NPEER=$((NPEER+1)); LAB=$(printf 'peer%02d' "$NPEER")
       else NSELF=$((NSELF+1)); LAB=$(printf 'self%02d' "$NSELF"); fi
       MAP="$MAP$a=$LAB ";;
  esac; }
flush() { [ -n "$HEAD" ] && echo "s $HEAD $INFO"; HEAD=; INFO=; }
sockets() { # two lines per socket from ss -> one "s" line with labels
  local line la lp pa pp ll pl n=0
  HEAD=; INFO=
  while IFS= read -r line; do
    case "$line" in
      [0-9]*) flush; set -- $line
        if [ "$#" -lt 4 ]; then echo "bad fields=$#"; continue; fi
        la=${3%:*}; lp=${3##*:}; pa=${4%:*}; pp=${4##*:}
        label "$la" self; ll=$LAB; label "$pa" peer; pl=$LAB
        HEAD="$ll:$lp $pl:$pp recvq=$1 sendq=$2"; n=$((n+1));;
      '') ;;
      *) set -- $line; INFO="$INFO${INFO:+ }$*";;
    esac
  done
  flush; echo "sn $n"; }
tcp() { # the two Tcp: lines of snmp -> key=value words
  local f=$1 a b h= v= o= i=0
  [ -r "$f" ] || { echo "snmp missing"; return; }
  while read -r a b; do [ "$a" = Tcp: ] || continue
    if [ -z "$h" ]; then h=$b; else v=$b; fi; done < "$f"
  [ -n "$h" ] && [ -n "$v" ] || { echo "snmp missing"; return; }
  set -- $v
  for a in $h; do i=$((i+1)); eval "b=\${$i}"
    case $a in ActiveOpens|PassiveOpens|AttemptFails|EstabResets|CurrEstab|InSegs|OutSegs|RetransSegs|InErrs|OutRsts) o="$o $a=$b";; esac
  done; echo "snmp$o"; }
dev() { # interface counters, loopback left out
  local f=$1 a rest any=0
  [ -r "$f" ] || { echo "dev missing"; return; }
  while read -r a rest; do case $a in
    lo:|Inter-*|face) ;;
    *:) set -- $rest; echo "dev ${a%:} rx_bytes=$1 rx_packets=$2 tx_bytes=$9 tx_packets=${10}"; any=1;;
  esac; done < "$f"
  [ "$any" -eq 1 ] || echo "dev missing"; }
main() {
  local i out
  if [ -n "$ROOT" ]; then P=${PID:-1}; else P=$(docker inspect -f '{{.State.Pid}}' "$C"); fi
  echo "@begin collector=1 kernel=$(uname -r) n=$N interval=$IV"
  echo "@container before $(ins)"
  i=1
  while [ "$i" -le "$N" ]; do
    echo "@sample $i t_ns=$(date +%s%N)"
    out=$(socks "$i"); echo "ssrc $?"
    sockets <<EOT
$out
EOT
    tcp "$ROOT/proc/$P/net/snmp"
    dev "$ROOT/proc/$P/net/dev"
    echo "led $(led)"
    echo "q t_ns=$(date +%s%N)"
    if [ "$i" -lt "$N" ]; then sleep "$IV"; fi
    i=$((i+1))
  done
  echo "@container after $(ins)"
  echo "@labels peers=$NPEER selves=$NSELF"
  echo "@end"
}
if command -v sha256sum >/dev/null 2>&1; then
  main | tee >(sha256sum | sed 's/^/host_sha256 /' >&2)
  wait
else
  main
fi
