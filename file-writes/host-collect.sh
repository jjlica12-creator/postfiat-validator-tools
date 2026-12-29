#!/bin/bash
# file-writes collector. Read-only: for the node's process it reads
# /proc/PID/io, every link in /proc/PID/fd, the matching /proc/PID/fdinfo file
# (pos, flags) and, for descriptors that point at a path, one stat call through
# the descriptor link (device, inode, size, allocated 512-byte blocks), plus
# one unprivileged server_info call per sample for the ledger number.
# Prints to stdout and writes nothing on the host. The fd links and the io file
# are readable only by root or by the user the process runs as: run it with sudo.
# Use:  ssh HOST 'sudo bash -s 16 60' < host-collect.sh > collect.txt 2> collect.err
# Arguments: samples (16), seconds between samples (60), container name (postfiatd).
# For tests: ROOT=<dir> uses <dir>/proc and <dir>/seq, strips <dir> from link
# targets, and PID=<n> is used instead of asking docker.
set -u
N=${1:-16}; IV=${2:-60}; C=${3:-postfiatd}; ROOT=${ROOT:-}
ins() { if [ -n "$ROOT" ]; then echo "StartedAt=test RestartCount=0"; else
  docker inspect -f 'StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}}' "$C"; fi; }
led() { if [ -n "$ROOT" ]; then cat "$ROOT/seq" 2>/dev/null; else
  curl -s -m 5 127.0.0.1:5005 -d '{"method":"server_info"}' |
    grep -o '"validated_ledger":{[^}]*}' | grep -o '"seq":[0-9]*' | cut -d: -f2; fi; }
if stat -L -c '%d' / >/dev/null 2>&1; then st() { stat -L -c '%d %i %s %b' "$1" 2>/dev/null; }
else st() { stat -L -f '%d %i %z %b' "$1" 2>/dev/null; }; fi
io7() { # the seven counters of one io file on one line, by name; fails if any is missing
  local k v a= b= c= d= e= f= g=
  while read -r k v; do case $k in
    rchar:) a=$v;; wchar:) b=$v;; syscr:) c=$v;; syscw:) d=$v;;
    read_bytes:) e=$v;; write_bytes:) f=$v;; cancelled_write_bytes:) g=$v;; esac
  done < "$1" 2>/dev/null
  [ -n "$a" ] && [ -n "$b" ] && [ -n "$c" ] && [ -n "$d" ] && [ -n "$e" ] && [ -n "$f" ] && [ -n "$g" ] || return 1
  echo "$a $b $c $d $e $f $g"
}
fdline() { # one line per descriptor; "gone FD" when it closes while being read
  local l=$1 n=${1##*/} t k v pos= fl= s
  t=$(readlink "$l" 2>/dev/null) && [ -r "$2/$n" ] || { echo "gone $n"; return; }
  while read -r k v; do case $k in pos:) pos=$v;; flags:) fl=$v;; esac
  done < "$2/$n" 2>/dev/null
  [ -n "$pos" ] && [ -n "$fl" ] || { echo "gone $n"; return; }
  case "$t" in
    /*) [ -e "$l" ] && s=$(st "$l") && [ -n "$s" ] || { echo "gone $n"; return; }
        [ -n "$ROOT" ] && t=${t#"$ROOT"}
        echo "f $n $fl $pos $s $t";;
    *)  t=${t%%:*}; echo "o $n $fl ${t:-unknown}";;   # socket, pipe, anon_inode: the kind only
  esac
}
main() {
  local P i io l
  if [ -n "$ROOT" ]; then P=${PID:-1}; else P=$(docker inspect -f '{{.State.Pid}}' "$C"); fi
  echo "@begin collector=1 kernel=$(uname -r) n=$N interval=$IV"
  echo "@container before $(ins)"
  i=1
  while [ "$i" -le "$N" ]; do
    echo "@sample $i t_ns=$(date +%s%N)"
    io=$(io7 "$ROOT/proc/$P/io") && echo "p $io"
    for l in "$ROOT/proc/$P/fd"/*; do fdline "$l" "$ROOT/proc/$P/fdinfo"; done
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
