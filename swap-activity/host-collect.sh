#!/bin/bash
# swap-activity collector. Read-only: reads /proc, the container's cgroup files,
# one unprivileged server_info call per sample and the sysstat history, and
# prints everything to stdout. It writes nothing on the host.
# Use:  ssh HOST 'bash -s 16 60' < host-collect.sh > collect.txt 2> collect.err
# Arguments: samples (16), seconds between samples (60), container name (postfiatd).
# For tests: ROOT=<dir> uses <dir>/proc, <dir>/sys, <dir>/sa and PID=<n> instead of docker.
set -u
N=${1:-16}; IV=${2:-60}; C=${3:-postfiatd}; ROOT=${ROOT:-}
ins() { if [ -n "$ROOT" ]; then echo "StartedAt=test RestartCount=0"; else
  sudo docker inspect -f 'StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}}' "$C"; fi; }
led() { if [ -n "$ROOT" ]; then cat "$ROOT/seq" 2>/dev/null; else
  curl -s -m 5 127.0.0.1:5005 -d '{"method":"server_info"}' |
    grep -o '"validated_ledger":{[^}]*}' | grep -o '"seq":[0-9]*' | cut -d: -f2; fi; }
psi() { awk -v n="$1" '{split($5,a,"="); print "psi", n "_" $1, a[2]}' "$2"; }
main() {
  if [ -n "$ROOT" ]; then P=${PID:-1}; else P=$(sudo docker inspect -f '{{.State.Pid}}' "$C"); fi
  CG=$ROOT/sys/fs/cgroup$(cut -d: -f3 "$ROOT/proc/$P/cgroup" | head -n 1)
  echo "@begin collector=1 kernel=$(uname -r) pagesize=$(getconf PAGESIZE) n=$N interval=$IV"
  echo "@container before $(ins)"
  i=1
  while [ "$i" -le "$N" ]; do
    echo "@sample $i t_ns=$(date +%s%N)"
    awk '$1~/^(pswpin|pswpout|pgmajfault|workingset_refault_anon|oom_kill)$/{print "vm",$1,$2}' "$ROOT/proc/vmstat"
    awk '$1~/^(pswpin|pswpout|pgmajfault|workingset_refault_anon)$/{print "cg",$1,$2}' "$CG/memory.stat"
    echo "cg swap_current $(cat "$CG/memory.swap.current")"
    sed 's/.*) //' "$ROOT/proc/$P/stat" | awk '{print "pr minflt",$8; print "pr majflt",$10}'
    awk '$1~/^(VmRSS|VmSwap):$/{sub(":","",$1); print "pr",$1,$2}' "$ROOT/proc/$P/status"
    awk '$1~/^(MemTotal|MemAvailable|SwapTotal|SwapFree):$/{sub(":","",$1); print "mi",$1,$2}' "$ROOT/proc/meminfo"
    psi mem "$ROOT/proc/pressure/memory"; psi io "$ROOT/proc/pressure/io"; psi cgmem "$CG/memory.pressure"
    echo "led seq $(led)"
    if [ "$i" -lt "$N" ]; then sleep "$IV"; fi
    i=$((i+1))
  done
  if [ -n "$ROOT" ]; then SA="$ROOT/sa"; else SA=/var/log/sysstat; fi
  for f in "$SA"/sa[0-9]*; do
    [ -f "$f" ] || continue
    echo "@sar W file=$(basename "$f")"
    if [ -n "$ROOT" ]; then cat "$f.W"; else sadf -d "$f" -- -W | cut -d';' -f2-; fi
    echo "@sar B file=$(basename "$f")"
    if [ -n "$ROOT" ]; then cat "$f.B"; else sadf -d "$f" -- -B | cut -d';' -f2-; fi
  done
  echo "@container after $(ins)"
  echo "@end"
}
if command -v sha256sum >/dev/null 2>&1; then
  main | tee >(sha256sum | sed 's/^/host_sha256 /' >&2)
  wait
else
  main
fi
