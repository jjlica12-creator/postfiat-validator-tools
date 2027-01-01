#!/bin/bash
# fd-census collector. Read-only: for the node's process it reads the links in
# /proc/PID/fd, the files in /proc/PID/fdinfo, /proc/PID/limits and
# /proc/PID/status, the host's /proc/sys/fs/file-nr and nr_open, lists the
# sockets of the node's network namespace with ss (type, state and inode only;
# addresses and ports are never printed) and makes one unprivileged server_info
# call per sample for the ledger number and the peer count. Prints to stdout and
# writes nothing on the host (no here-documents, no here-strings, no temp files).
# /proc/PID/fd of another user's process needs root:
# Use:  ssh HOST 'sudo bash -s 16 60' < host-collect.sh > collect.txt 2> collect.err
# Arguments: samples (16), seconds between samples (60), container name (postfiatd).
# For tests: ROOT=<dir> uses <dir>/proc, <dir>/ss, <dir>/seq and <dir>/peers, and
# PID=<n> instead of docker.
set -u
N=${1:-16}; IV=${2:-60}; C=${3:-postfiatd}; ROOT=${ROOT:-}
ins() { if [ -n "$ROOT" ]; then echo "StartedAt=test RestartCount=0"; else
  docker inspect -f 'StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}}' "$C"; fi; }
info() { # ledger number and peer count from one server_info call
  local j s p
  if [ -n "$ROOT" ]; then
    s=; p=
    [ -r "$ROOT/seq" ] && read -r s < "$ROOT/seq"
    [ -r "$ROOT/peers" ] && read -r p < "$ROOT/peers"
  else
    j=$(curl -s -m 5 127.0.0.1:5005 -d '{"method":"server_info"}')
    s=$(printf '%s' "$j" | grep -o '"validated_ledger":{[^}]*}' | grep -o '"seq":[0-9]*' | cut -d: -f2)
    p=$(printf '%s' "$j" | grep -o '"peers":[0-9]*' | cut -d: -f2)
  fi
  echo "led ${s:--} peers=${p:--}"
}
socks() { # one line per socket of the namespace: inode, type, state
  if [ -n "$ROOT" ]; then [ -r "$ROOT/ss" ] && cat "$ROOT/ss"
  else nsenter -t "$1" -n ss -H -e -a -t -u -x 2>/dev/null; fi
}
one() { # one descriptor: f FD KIND ID FLAGS NAME, and e lines for an epoll descriptor
  local l=$1 fd=${1##*/} t k id=- fl=- mnt=- ino=- a b c d name=- ep=
  t=$(readlink "$l" 2>/dev/null) || { echo "gone $fd"; return; }
  if [ -r "$P_DIR/fdinfo/$fd" ]; then
    while read -r a b c d; do case $a in
      flags:) fl=$b;; mnt_id:) mnt=$b;; ino:) ino=$b;;
      tfd:) ep="$ep$b ${d%% *}
";;
    esac; done < "$P_DIR/fdinfo/$fd"
  fi
  case $t in
    socket:\[*\]) k=socket; id=${t#socket:[}; id=${id%]};;
    pipe:\[*\]) k=pipe; id=${t#pipe:[}; id=${id%]};;
    anon_inode:*) k=${t#anon_inode:}; k=${k#[}; k=${k%]}; id=$ino;;
    /*" (deleted)") k=delfile; id=$mnt:$ino; name=${t% (deleted)}; name=${name##*/};;
    /*) if [ -c "$l" ]; then k=chr; elif [ -d "$l" ]; then k=dir; else k=file; fi
        id=$mnt:$ino; name=${t##*/};;
    *) k=other; id=$ino;;
  esac
  echo "f $fd $k $id $fl $name"
  if [ "$k" = eventpoll ]; then
    if [ -r "$P_DIR/fdinfo/$fd" ]; then
      printf '%s' "$ep" | while read -r a b; do echo "e $fd $a $b"; done
      echo "ep $fd ok"
    else echo "ep $fd missing"; fi
  fi
}
main() {
  local P i l a b c n m x rest so ha
  if [ -n "$ROOT" ]; then P=${PID:-1}; else P=$(docker inspect -f '{{.State.Pid}}' "$C"); fi
  P_DIR="$ROOT/proc/$P"
  echo "@begin collector=1 kernel=$(uname -r) n=$N interval=$IV"
  echo "@container before $(ins)"
  i=1
  while [ "$i" -le "$N" ]; do
    echo "@sample $i t_ns=$(date +%s%N)"
    so=-; ha=-
    if [ -r "$P_DIR/limits" ]; then
      while read -r a b c x rest; do [ "$a $b $c" = "Max open files" ] && { so=$x; ha=${rest%% *}; }; done < "$P_DIR/limits"
    fi
    if [ "$so" = - ]; then echo "lim missing"; else echo "lim soft=$so hard=$ha"; fi
    a=-; b=-
    if [ -r "$P_DIR/status" ]; then
      while read -r x rest; do case $x in FDSize:) a=$rest;; Threads:) b=$rest;; esac; done < "$P_DIR/status"
    fi
    echo "st fdsize=$a threads=$b"
    if [ -r "$ROOT/proc/sys/fs/file-nr" ]; then read -r a b c < "$ROOT/proc/sys/fs/file-nr"; x=-
      [ -r "$ROOT/proc/sys/fs/nr_open" ] && read -r x < "$ROOT/proc/sys/fs/nr_open"
      echo "nr alloc=$a unused=$b max=$c nr_open=$x"
    else echo "nr missing"; fi
    if [ -d "$P_DIR/fd" ] && [ -r "$P_DIR/fd" ]; then
      n=0; for l in "$P_DIR/fd"/*; do [ -L "$l" ] || continue; n=$((n+1)); one "$l"; done
      m=0; for l in "$P_DIR/fd"/*; do [ -L "$l" ] && m=$((m+1)); done
      echo "n first=$n second=$m"
    else echo "n missing"; fi
    n=0
    while read -r a b rest; do
      [ -n "$a" ] || continue
      x=-; case " $rest " in *" ino:"*) x=${rest##*ino:}; x=${x%% *};; esac
      echo "s $x $a $b"; n=$((n+1))
    done < <(socks "$P")
    [ "$n" -gt 0 ] || echo "s missing"
    info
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
