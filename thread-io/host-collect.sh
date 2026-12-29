#!/bin/bash
# thread-io collector. Read-only: reads /proc/PID/io and /proc/PID/stat and, for
# every thread, /proc/PID/task/TID/{io,stat,comm}, plus one unprivileged
# server_info call per sample for the ledger number. Prints to stdout and
# writes nothing on the host. The io files are readable only by root or by the
# user the process runs as, so run it with sudo.
# Use:  ssh HOST 'sudo bash -s 16 60' < host-collect.sh > collect.txt 2> collect.err
# Arguments: samples (16), seconds between samples (60), container name (postfiatd).
# For tests: ROOT=<dir> uses <dir>/proc and <dir>/seq, and PID=<n> instead of docker.
set -u
N=${1:-16}; IV=${2:-60}; C=${3:-postfiatd}; ROOT=${ROOT:-}
ins() { if [ -n "$ROOT" ]; then echo "StartedAt=test RestartCount=0"; else
  docker inspect -f 'StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}}' "$C"; fi; }
led() { if [ -n "$ROOT" ]; then cat "$ROOT/seq" 2>/dev/null; else
  curl -s -m 5 127.0.0.1:5005 -d '{"method":"server_info"}' |
    grep -o '"validated_ledger":{[^}]*}' | grep -o '"seq":[0-9]*' | cut -d: -f2; fi; }
io7() { # the seven counters of one io file on one line, by name; fails if any is missing
  local k v a= b= c= d= e= f= g=
  while read -r k v; do case $k in
    rchar:) a=$v;; wchar:) b=$v;; syscr:) c=$v;; syscw:) d=$v;;
    read_bytes:) e=$v;; write_bytes:) f=$v;; cancelled_write_bytes:) g=$v;; esac
  done < "$1" 2>/dev/null
  [ -n "$a" ] && [ -n "$b" ] && [ -n "$c" ] && [ -n "$d" ] && [ -n "$e" ] && [ -n "$f" ] && [ -n "$g" ] || return 1
  echo "$a $b $c $d $e $f $g"
}
thread() { # one line per thread; "gone TID" when it exits while being read
  local d=$1 tid=${1##*/} st io cm
  { read -r st < "$d/stat" && io=$(io7 "$d/io") && read -r cm < "$d/comm"; } 2>/dev/null ||
    { echo "gone $tid"; return; }
  set -- ${st##*) }          # fields after the name: $20 starttime
  echo "t $tid ${20} $io $cm"
}
main() {
  local P i st d io
  if [ -n "$ROOT" ]; then P=${PID:-1}; else P=$(docker inspect -f '{{.State.Pid}}' "$C"); fi
  echo "@begin collector=1 kernel=$(uname -r) n=$N interval=$IV"
  echo "@container before $(ins)"
  i=1
  while [ "$i" -le "$N" ]; do
    echo "@sample $i t_ns=$(date +%s%N)"
    read -r st < "$ROOT/proc/$P/stat"; set -- ${st##*) }
    io=$(io7 "$ROOT/proc/$P/io") && echo "p $io ${20}"
    for d in "$ROOT/proc/$P/task"/*; do thread "$d"; done
    io=$(io7 "$ROOT/proc/$P/io") && echo "q $io $(date +%s%N)"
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
