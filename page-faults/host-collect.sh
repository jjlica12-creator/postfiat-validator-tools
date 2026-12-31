#!/bin/bash
# page-faults collector. Read-only: reads /proc/PID/stat, for every thread
# /proc/PID/task/TID/{stat,comm}, the container cgroup's memory.stat and
# cgroup.procs, the host's /proc/vmstat, and makes one unprivileged server_info
# call per sample for the ledger number. Prints to stdout and writes nothing on
# the host (no here-documents, no temp files).
# Use:  ssh HOST 'bash -s 16 60' < host-collect.sh > collect.txt 2> collect.err
# Arguments: samples (16), seconds between samples (60), container name (postfiatd).
# For tests: ROOT=<dir> uses <dir>/proc, <dir>/sys and <dir>/seq, and PID=<n>
# instead of docker.
set -u
N=${1:-16}; IV=${2:-60}; C=${3:-postfiatd}; ROOT=${ROOT:-}
KEYS="pgfault pgmajfault workingset_refault_anon workingset_refault_file pswpin thp_fault_alloc"
ins() { if [ -n "$ROOT" ]; then echo "StartedAt=test RestartCount=0"; else
  sudo docker inspect -f 'StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}}' "$C"; fi; }
led() { if [ -n "$ROOT" ]; then cat "$ROOT/seq" 2>/dev/null; else
  curl -s -m 5 127.0.0.1:5005 -d '{"method":"server_info"}' |
    grep -o '"validated_ledger":{[^}]*}' | grep -o '"seq":[0-9]*' | cut -d: -f2; fi; }
thread() { # one line per thread; "gone TID" when it exits while being read
  local d=$1 tid=${1##*/} st cm
  { read -r st < "$d/stat" && read -r cm < "$d/comm"; } 2>/dev/null || { echo "gone $tid"; return; }
  set -- ${st##*) }          # fields after the name: $8 minflt, $10 majflt, $20 starttime
  [ "$#" -ge 20 ] || { echo "gone $tid"; return; }
  echo "t $tid ${20} $8 ${10} $cm"
}
pick() { # file of "key value" lines -> the wanted keys as key=value, "-" when the file has no such key
  local k v o= w
  local pgfault=- pgmajfault=- workingset_refault_anon=- workingset_refault_file=- pswpin=- thp_fault_alloc=-
  while read -r k v; do case $k in
    pgfault) pgfault=$v;; pgmajfault) pgmajfault=$v;; workingset_refault_anon) workingset_refault_anon=$v;;
    workingset_refault_file) workingset_refault_file=$v;; pswpin) pswpin=$v;; thp_fault_alloc) thp_fault_alloc=$v;;
  esac; done < "$1"
  for w in $KEYS; do o="$o $w=${!w}"; done; echo "$o"; }
count() { local n=0 x; while read -r x; do n=$((n+1)); done < "$1"; echo "$n"; }
main() {
  local P i st d G= cg
  if [ -n "$ROOT" ]; then P=${PID:-1}; else P=$(sudo docker inspect -f '{{.State.Pid}}' "$C"); fi
  if [ -r "$ROOT/proc/$P/cgroup" ]; then
    while IFS= read -r cg; do case $cg in 0::*) G="$ROOT/sys/fs/cgroup${cg#0::}";; esac
    done < "$ROOT/proc/$P/cgroup"
  fi
  echo "@begin collector=1 kernel=$(uname -r) page_size=$(getconf PAGESIZE) cpus=$(getconf _NPROCESSORS_ONLN) n=$N interval=$IV"
  echo "@container before $(ins)"
  i=1
  while [ "$i" -le "$N" ]; do
    echo "@sample $i t_ns=$(date +%s%N)"
    read -r st < "$ROOT/proc/$P/stat"; set -- ${st##*) }
    echo "p $8 ${10} ${18} ${20}"
    for d in "$ROOT/proc/$P/task"/*; do thread "$d"; done
    read -r st < "$ROOT/proc/$P/stat"; set -- ${st##*) }
    echo "q $8 ${10} ${18} $(date +%s%N)"
    if [ -n "$G" ] && [ -r "$G/memory.stat" ]; then echo "cg$(pick "$G/memory.stat")"; else echo "cg missing"; fi
    if [ -n "$G" ] && [ -r "$G/cgroup.procs" ]; then echo "cgn procs=$(count "$G/cgroup.procs")"; else echo "cgn missing"; fi
    if [ -r "$ROOT/proc/vmstat" ]; then echo "vm$(pick "$ROOT/proc/vmstat")"; else echo "vm missing"; fi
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
