#!/bin/bash
# One-off, read-only side checks behind three statements of the sample report.
# Prints versions, inode numbers and counts only; no address, writes nothing.
# Use: ssh HOST 'sudo bash -s' < side-checks.sh        (argument: container name)
set -u
C=${1:-postfiatd}; P=$(docker inspect -f '{{.State.Pid}}' "$C"); D=$(pgrep -x dockerd | head -n 1)
echo "time: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
echo "ss: $(ss -V)"
echo "docker: $(docker version --format 'server {{.Server.Version}} built with {{.Server.GoVersion}}')"
echo "network namespaces on the host: $(lsns -t net -n | wc -l)"
echo "listeners on the resolver address in the container's namespace (kind, state, inode):"
nsenter -t "$P" -n ss -H -4 -tuMlne | awk '$5 ~ /^127\.0\.0\.11:/ { ino = "-"; for (i = 6; i <= NF; i++) if ($i ~ /^ino:/) ino = $i; print "  " $1, $2, ino }'
lists() { # inode numbers of every socket the namespace of PID $1 lists
  nsenter -t "$1" -n ss -H -a -e 2>/dev/null | grep -o 'ino:[0-9]*' | cut -d: -f2
  awk 'NR>1{print $NF}' "/proc/$1/net/netlink"; awk 'NR>1{print $7}' "/proc/$1/net/unix"; awk 'NR>1{print $9}' "/proc/$1/net/packet"
}
H=$(lists 1 | sort -u); K=$(lists "$P" | sort -u)
F=$(for f in /proc/"$D"/fd/*; do readlink "$f"; done | sed -n 's/^socket:\[\([0-9]*\)\]$/\1/p' | sort -u)
inboth() { comm -12 <(printf '%s\n' "$1") <(printf '%s\n' "$2"); }
echo "dockerd socket descriptors (distinct inodes): $(printf '%s\n' "$F" | grep -c .)"
echo "  in a list of the host's namespace: $(inboth "$F" "$H" | grep -c .)"
echo "  in a list of the container's namespace: $(inboth "$F" "$K" | grep -c .) (inodes: $(inboth "$F" "$K" | sort -n | tr '\n' ' '))"
echo "  in neither: $(comm -23 <(printf '%s\n' "$F") <(printf '%s\n%s\n' "$H" "$K" | sort -u) | grep -c .)"
echo "container $(grep '^sockets' "/proc/$P/net/sockstat")"
echo "container state: $(docker inspect -f 'StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}}' "$C")"
