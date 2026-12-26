#!/bin/sh
# host-sysstat.sh - print the memory and swap history sysstat already keeps, read-only.
#
#   ssh VALIDATOR_HOST sh -s < host-sysstat.sh > sysstat-memory.txt
#
# For every daily file in /var/log/sysstat it prints `sadf -d FILE -- -r` (memory) and
# `sadf -d FILE -- -S` (swap) with the first column (the host name) cut off.
# Times are UTC.  Writes nothing on the host.
for f in /var/log/sysstat/sa[0-9][0-9]; do
    [ -f "$f" ] || continue
    echo "== $(basename "$f") memory"
    LC_ALL=C sadf -d "$f" -- -r | cut -d';' -f2-
    echo "== $(basename "$f") swap"
    LC_ALL=C sadf -d "$f" -- -S | cut -d';' -f2-
done
