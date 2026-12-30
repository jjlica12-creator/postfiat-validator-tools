#!/bin/bash
# cpu-wait collector. Read-only: reads /proc/PID/stat, for every thread
# /proc/PID/task/TID/{stat,schedstat,status,comm}, the container cgroup's
# cpu.stat, cpu.max, cpu.weight, cpu.pressure, cgroup.procs and cgroup.threads,
# the host's /proc/pressure/cpu, /proc/stat (first line) and /proc/loadavg, and
# makes one unprivileged server_info call per sample for the ledger number.
# Prints to stdout and writes nothing on the host.
# Use:  ssh HOST 'bash -s 16 60' < host-collect.sh > collect.txt 2> collect.err
# Arguments: samples (16), seconds between samples (60), container name (postfiatd).
# For tests: ROOT=<dir> uses <dir>/proc, <dir>/sys and <dir>/seq, and PID=<n>
# instead of docker.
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
  [ -r "$d/status" ] || { echo "gone $tid"; return; }
  while read -r k v; do case $k in
    voluntary_ctxt_switches:) vol=$v;; nonvoluntary_ctxt_switches:) inv=$v;; esac
  done < "$d/status"
  [ -n "$vol" ] && [ -n "$inv" ] || { echo "gone $tid"; return; }
  set -- ${st##*) }          # fields after the name: $12 utime, $13 stime, $20 starttime
  echo "t $tid ${20} ${12} ${13} $ss $vol $inv $cm"
}
kv() { # file of "key value" lines -> key=value words on one line
  local k v o=
  while read -r k v; do o="$o $k=$v"; done < "$1"; echo "$o"; }
psi() { # pressure file -> some=<total> full=<total>
  local w r o=
  while read -r w r; do o="$o $w=${r##*total=}"; done < "$1"; echo "$o"; }
count() { local n=0 x; while read -r x; do n=$((n+1)); done < "$1"; echo "$n"; }
main() {
  local P i st d G= cg
  if [ -n "$ROOT" ]; then P=${PID:-1}; else P=$(sudo docker inspect -f '{{.State.Pid}}' "$C"); fi
  if [ -r "$ROOT/proc/$P/cgroup" ]; then
    while IFS= read -r cg; do case $cg in 0::*) G="$ROOT/sys/fs/cgroup${cg#0::}";; esac
    done < "$ROOT/proc/$P/cgroup"
  fi
  echo "@begin collector=1 kernel=$(uname -r) clk_tck=$(getconf CLK_TCK) cpus=$(getconf _NPROCESSORS_ONLN) n=$N interval=$IV"
  echo "@container before $(ins)"
  if [ -n "$G" ] && [ -r "$G/cpu.max" ] && [ -r "$G/cpu.weight" ]; then
    read -r st < "$G/cpu.max"; read -r d < "$G/cpu.weight"; echo "@cgroup max=${st// /,} weight=$d"
  else echo "@cgroup missing"; fi
  i=1
  while [ "$i" -le "$N" ]; do
    echo "@sample $i t_ns=$(date +%s%N)"
    read -r st < "$ROOT/proc/$P/stat"; set -- ${st##*) }
    echo "p ${12} ${13} ${18} ${20}"
    for d in "$ROOT/proc/$P/task"/*; do thread "$d"; done
    read -r st < "$ROOT/proc/$P/stat"; set -- ${st##*) }
    echo "q ${12} ${13} ${18} $(date +%s%N)"
    if [ -n "$G" ] && [ -r "$G/cpu.stat" ]; then echo "cg$(kv "$G/cpu.stat")"; else echo "cg missing"; fi
    if [ -n "$G" ] && [ -r "$G/cgroup.procs" ] && [ -r "$G/cgroup.threads" ]; then
      echo "cgn procs=$(count "$G/cgroup.procs") threads=$(count "$G/cgroup.threads")"; else echo "cgn missing"; fi
    if [ -n "$G" ] && [ -r "$G/cpu.pressure" ]; then echo "psi cgroup$(psi "$G/cpu.pressure")"; else echo "psi cgroup missing"; fi
    if [ -r "$ROOT/proc/pressure/cpu" ]; then echo "psi host$(psi "$ROOT/proc/pressure/cpu")"; else echo "psi host missing"; fi
    if [ -r "$ROOT/proc/stat" ]; then read -r st < "$ROOT/proc/stat"; set -- $st
      echo "hst user=$2 nice=$3 system=$4 idle=$5 iowait=$6 irq=$7 softirq=$8 steal=$9"; else echo "hst missing"; fi
    if [ -r "$ROOT/proc/loadavg" ]; then read -r st < "$ROOT/proc/loadavg"; set -- $st; echo "load $1 $2 $3 $4"; else echo "load missing"; fi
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
