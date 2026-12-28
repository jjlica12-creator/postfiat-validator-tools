#!/bin/bash
# thread-cpu collector. Read-only: reads /proc/PID/stat and, for every thread,
# /proc/PID/task/TID/{stat,schedstat,status,comm}, plus one unprivileged
# server_info call per sample for the ledger number. Prints to stdout and
# writes nothing on the host.
# Use:  ssh HOST 'bash -s 16 60' < host-collect.sh > collect.txt 2> collect.err
# Arguments: samples (16), seconds between samples (60), container name (postfiatd).
# For tests: ROOT=<dir> uses <dir>/proc and <dir>/seq, and PID=<n> instead of docker.
set -u
N=${1:-16}; IV=${2:-60}; C=${3:-postfiatd}; ROOT=${ROOT:-}
ins() { if [ -n "$ROOT" ]; then echo "StartedAt=test RestartCount=0"; else
  sudo docker inspect -f 'StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}}' "$C"; fi; }
led() { if [ -n "$ROOT" ]; then cat "$ROOT/seq" 2>/dev/null; else
  curl -s -m 5 127.0.0.1:5005 -d '{"method":"server_info"}' |
    grep -o '"validated_ledger":{[^}]*}' | grep -o '"seq":[0-9]*' | cut -d: -f2; fi; }
thread() { # one line per thread; "gone TID" when it exits while being read
  local d=$1 tid=${1##*/} st ss cm k v vol= inv=
  { read -r st < "$d/stat" && read -r ss < "$d/schedstat" && read -r cm < "$d/comm"; } 2>/dev/null ||
    { echo "gone $tid"; return; }
  while read -r k v; do case $k in
    voluntary_ctxt_switches:) vol=$v;; nonvoluntary_ctxt_switches:) inv=$v;; esac
  done < "$d/status" 2>/dev/null
  [ -n "$vol" ] && [ -n "$inv" ] || { echo "gone $tid"; return; }
  set -- ${st##*) }          # fields after the name: $12 utime, $13 stime, $20 starttime
  echo "t $tid ${20} ${12} ${13} $ss $vol $inv $cm"
}
main() {
  local P i st d
  if [ -n "$ROOT" ]; then P=${PID:-1}; else P=$(sudo docker inspect -f '{{.State.Pid}}' "$C"); fi
  echo "@begin collector=1 kernel=$(uname -r) clk_tck=$(getconf CLK_TCK) cpus=$(getconf _NPROCESSORS_ONLN) n=$N interval=$IV"
  echo "@container before $(ins)"
  i=1
  while [ "$i" -le "$N" ]; do
    echo "@sample $i t_ns=$(date +%s%N)"
    read -r st < "$ROOT/proc/$P/stat"; set -- ${st##*) }
    echo "p ${12} ${13} ${18} ${20}"
    for d in "$ROOT/proc/$P/task"/*; do thread "$d"; done
    read -r st < "$ROOT/proc/$P/stat"; set -- ${st##*) }
    echo "q ${12} ${13} ${18} $(date +%s%N)"
    echo "led $(led)"
    if [ "$i" -lt "$N" ]; then sleep "$IV"; fi
    i=$((i+1))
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
