#!/bin/sh
# reproduce.sh - re-derive the sample run from the published input and compare.
#
#   sh reproduce.sh            (run inside this folder; needs python3 and awk)
#
# 1. runs the self-test and the mutation run and compares their output,
# 2. parses sample-run/exclusion-lines.log into a temporary folder and compares
#    the report and the CSV byte for byte with the files in sample-run/,
# 3. counts the main figures a second way with awk and compares them with
#    sample-run/awk-counts.txt.
# Writes only to a temporary folder, which it removes. Exit 0 = everything equal.
set -u
cd "$(dirname "$0")" || exit 2
IN=sample-run/exclusion-lines.log
T=$(mktemp -d "${TMPDIR:-/tmp}/exclfetch.XXXXXX") || exit 2
cleanup() { [ -n "$T" ] && [ -d "$T" ] && rm -rf "$T"; }
trap cleanup EXIT; trap 'exit 130' INT; trap 'exit 143' TERM; trap 'exit 129' HUP
if command -v sha256sum >/dev/null 2>&1; then SHA="sha256sum"; else SHA="shasum -a 256"; fi
bad=0
same() { if cmp -s "$1" "$2"; then echo "same      $3"; else echo "MISMATCH  $3"; bad=$((bad+1)); fi; }

echo "== input"
$SHA "$IN"
echo "lines: $(wc -l < "$IN" | tr -d ' ')"

echo "== self-test"
python3 selftest.py > "$T/selftest.txt" 2>&1; st=$?
tail -n 1 "$T/selftest.txt"
[ "$st" -eq 0 ] || { echo "MISMATCH self-test exit $st"; bad=$((bad+1)); }
same "$T/selftest.txt" sample-run/selftest.txt selftest.txt

echo "== mutation run"
python3 mutants.py > "$T/mutants.txt" 2>&1; mt=$?
tail -n 1 "$T/mutants.txt"
[ "$mt" -eq 0 ] || { echo "MISMATCH mutation run exit $mt"; bad=$((bad+1)); }
same "$T/mutants.txt" sample-run/mutants.txt mutants.txt

echo "== parse and compare with sample-run/"
python3 exclfetch.py "$IN" \
    --name 'exclusion-lines.log (216 lines kept from debug.log-20261224-000001)' \
    --log-start '2026-Dec-23 15:00:03.824923778' --log-end '2026-Dec-24 00:00:03.283662176' \
    --report "$T/REPORT.md" --csv "$T/fetches.csv" --note-file sample-run/RUN-NOTES.md
same "$T/REPORT.md" sample-run/REPORT.md REPORT.md
same "$T/fetches.csv" sample-run/fetches.csv fetches.csv

echo "== second count with awk"
awk -f second-opinion.awk "$IN" > "$T/awk-counts.txt"
same "$T/awk-counts.txt" sample-run/awk-counts.txt awk-counts.txt
grep -E '^(fetch_ok_lines|closing_all_ok_lines|gaps|gap_min_ms|gap_max_ms)=' "$T/awk-counts.txt"
grep -E '^\| (Fetch cycles|Per-source results: fetched|Gaps measured|Shortest gap|Longest gap)' "$T/REPORT.md"

echo "== result: $bad mismatches"
[ "$bad" -eq 0 ]
