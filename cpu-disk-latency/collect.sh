#!/bin/sh
# collect.sh - save the sysstat history a host already keeps as text files.
# Read-only: it only runs sadf on existing files and writes into OUTDIR.
# Usage: collect.sh OUTDIR [SA_DIR]     (SA_DIR default /var/log/sysstat)
# The hostname column is replaced with "host" so the files can be shared.
set -eu
OUT="${1:?usage: collect.sh OUTDIR [SA_DIR]}"
SA_DIR="${2:-/var/log/sysstat}"
command -v sadf >/dev/null || { echo "sadf not found (sysstat is not installed)" >&2; exit 3; }
mkdir -p "$OUT"
: > "$OUT/cpu.csv"; : > "$OUT/queue.csv"; : > "$OUT/disk.csv"; : > "$OUT/files.txt"
n=0
for f in "$SA_DIR"/sa[0-9][0-9]; do
    [ -f "$f" ] || continue
    n=$((n + 1))
    echo "$(basename "$f") $(stat -c '%s %y' "$f" 2>/dev/null || true)" >> "$OUT/files.txt"
    sadf -d "$f" -- -u ALL | awk -F';' 'BEGIN{OFS=";"} /^#/{print;next} {$1="host";print}' >> "$OUT/cpu.csv"
    sadf -d "$f" -- -q     | awk -F';' 'BEGIN{OFS=";"} /^#/{print;next} {$1="host";print}' >> "$OUT/queue.csv"
    sadf -d "$f" -- -d     | awk -F';' 'BEGIN{OFS=";"} /^#/{print;next} {$1="host";print}' >> "$OUT/disk.csv"
done
[ "$n" -gt 0 ] || { echo "no sa?? files in $SA_DIR" >&2; exit 3; }
{
    echo "ncpu=$(nproc)"
    echo "sa_files=$n"
    echo "collected_utc=$(date -u '+%Y-%m-%d %H:%M:%S')"
    echo "sysstat=$(sadf -V 2>&1 | head -n 1)"
} > "$OUT/meta.txt"
echo "collected $n file(s) into $OUT"
