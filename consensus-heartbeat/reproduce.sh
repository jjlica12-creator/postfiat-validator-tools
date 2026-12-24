#!/bin/sh
# reproduce.sh - re-derive the sample run from the published input and compare.
#
#   sh reproduce.sh            (run inside this folder; needs python3, awk, gzip)
#
# 1. runs the self-test and the mutation run and compares their output,
# 2. decodes sample-run/heartbeat-lines.log.gz into a temporary folder and
#    compares the report and both CSV files byte for byte with sample-run/,
# 3. counts the main figures a second way with awk and compares them with
#    sample-run/awk-counts.txt.
# Writes only to a temporary folder, which it removes. Exit 0 = everything equal.
# (sh check-refs.sh, which needs the network, checks the source references.)
set -u
cd "$(dirname "$0")" || exit 2
IN=sample-run/heartbeat-lines.log.gz
T=$(mktemp -d "${TMPDIR:-/tmp}/hbdecode.XXXXXX") || exit 2
cleanup() { [ -n "$T" ] && [ -d "$T" ] && rm -rf "$T"; }
trap cleanup EXIT; trap 'exit 130' INT; trap 'exit 143' TERM; trap 'exit 129' HUP
if command -v sha256sum >/dev/null 2>&1; then SHA="sha256sum"; else SHA="shasum -a 256"; fi
bad=0
same() { if cmp -s "$1" "$2"; then echo "same      $3"; else echo "MISMATCH  $3"; bad=$((bad+1)); fi; }

echo "== input"
$SHA "$IN"
echo "uncompressed: $(gzip -dc "$IN" | $SHA | cut -d' ' -f1)  lines: $(gzip -dc "$IN" | wc -l | tr -d ' ')"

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

echo "== decode and compare with sample-run/"
python3 hbdecode.py "$IN" \
    --name 'heartbeat-lines.log.gz (the 32,379 heartbeat lines of debug.log-20261224-000001)' \
    --report "$T/REPORT.md" --rounds "$T/rounds.csv" --hours "$T/hours.csv" --note-file sample-run/RUN-NOTES.md
same "$T/REPORT.md" sample-run/REPORT.md REPORT.md
same "$T/hours.csv" sample-run/hours.csv hours.csv
gzip -dc sample-run/rounds.csv.gz > "$T/rounds-published.csv"
same "$T/rounds.csv" "$T/rounds-published.csv" "rounds.csv (published as rounds.csv.gz)"

echo "== second count with awk"
gzip -dc "$IN" | awk -f second-opinion.awk > "$T/awk-counts.txt"
same "$T/awk-counts.txt" sample-run/awk-counts.txt awk-counts.txt
grep -E '^(heartbeat_lines|ledgers_closed|rounds_accepted|no_consensus_yet|tx_not_ct|establish_seconds_[0-9]+)=' "$T/awk-counts.txt"
grep -E '^\| (Heartbeat lines decoded|Ledgers closed|Rounds accepted|`no_consensus`|`tx_not_ct`) ' "$T/REPORT.md"

echo "== result: $bad mismatches"
[ "$bad" -eq 0 ]
