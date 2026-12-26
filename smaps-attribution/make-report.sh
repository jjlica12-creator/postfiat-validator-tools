#!/bin/sh
# make-report.sh - build the sample report from the saved snapshots.
#
#   sh make-report.sh OUTDIR        (run inside this folder)
#
# Writes OUTDIR/REPORT.md, classes.csv, heaps.csv, mappings.csv and tool-output.txt.
# The same command made sample-run/, so reproduce.sh can compare byte for byte.
set -u
OUT=${1:?usage: sh make-report.sh OUTDIR}
cd "$(dirname "$0")" || exit 2
python3 smapsattr.py sample-run/snap1.txt sample-run/snap2.txt \
    --csv "$OUT/classes.csv" --heaps-csv "$OUT/heaps.csv" --maps-csv "$OUT/mappings.csv" --report "$OUT/REPORT.md" \
    --source "\`sample-run/snap1.txt\` and \`sample-run/snap2.txt\`: two snapshots of one postfiatd 1.0.9 process, taken 946 seconds apart on 2026-12-26 with \`host-snapshot.sh\`. Each holds \`/proc/PID/smaps\` (read once), with \`/proc/PID/status\` and \`/proc/PID/smaps_rollup\` read just before and just after it, and the SHA-256 of the smaps text computed on the host." \
    --source "SHA-256 of the two files: \`$(shasum -a 256 sample-run/snap1.txt | cut -d' ' -f1)\` and \`$(shasum -a 256 sample-run/snap2.txt | cut -d' ' -f1)\`. The hashes of the smaps text inside them are in the tables below." \
    --source "Node: a testnet validator in Docker on a host with 2 CPUs, 3.8 GB of memory and 8 GB of swap; process up 23 days." \
    --section sample-run/sections/10-findings.md \
    --section sample-run/sections/20-host-commands.md \
    --section sample-run/sections/30-checks.md > "$OUT/tool-output.txt"
