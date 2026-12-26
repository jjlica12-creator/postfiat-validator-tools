#!/bin/sh
# make-report.sh - build the sample report from the saved input.
#
#   sh make-report.sh OUTDIR        (run inside this folder)
#
# Writes OUTDIR/REPORT.md, OUTDIR/counters.csv and OUTDIR/tool-output.txt.  The same
# command made sample-run/REPORT.md, so reproduce.sh can compare byte for byte.
set -u
OUT=${1:?usage: sh make-report.sh OUTDIR}
cd "$(dirname "$0")" || exit 2
python3 countsgrowth.py \
    --csv "$OUT/counters.csv" --report "$OUT/REPORT.md" \
    --sysstat sample-run/sysstat-memory.txt \
    --source "\`sample-run/dec19-get_counts.json\`: one \`get_counts\` answer saved on 2026-12-19 with the default \`min_count\` (10), from the same node. It is the file \`rpc-fieldref/samples/get_counts.json\` of this repository, unchanged." \
    --source "\`sample-run/series.jsonl\`: 16 answers one minute apart with \`min_count\` 0, taken on 2026-12-26 with \`host-series.sh\`, each with the node process's memory lines from \`/proc/PID/status\`." \
    --source "\`sample-run/sysstat-memory.txt\`: the memory and swap history the host's sysstat keeps (9 daily files), printed with \`host-sysstat.sh\`. Host-wide figures, not the node process alone." \
    --source "Node: postfiatd 1.0.9 in Docker, a testnet validator on a host with 2 CPUs, 3.8 GB of memory and 8 GB of swap." \
    --section sample-run/sections/10-findings.md \
    --section sample-run/sections/20-host-commands.md \
    --section sample-run/sections/30-checks.md \
    sample-run/dec19-get_counts.json sample-run/series.jsonl > "$OUT/tool-output.txt"
