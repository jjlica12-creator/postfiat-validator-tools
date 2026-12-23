#!/bin/sh
# reproduce.sh - re-derive the sample run from the published input and compare.
#
#   sh reproduce.sh            (run inside this folder; needs python3, awk, gzip)
#
# 1. runs the self-test and the mutation run,
# 2. parses sample-run/events.txt.gz into a temporary folder, three times with
#    different PYTHONHASHSEED values, and compares every output byte for byte
#    with the files in sample-run/,
# 3. counts the main figures a second way with awk and compares them with
#    sample-run/awk-counts.txt and with result.json.
# Writes only to a temporary folder, which it removes. Exit 0 = everything equal.
set -u
cd "$(dirname "$0")" || exit 2
IN=sample-run/events.txt.gz
T=$(mktemp -d "${TMPDIR:-/tmp}/txdisputes.XXXXXX") || exit 2
cleanup() { [ -n "$T" ] && [ -d "$T" ] && rm -rf "$T"; }
trap cleanup EXIT; trap 'exit 130' INT; trap 'exit 143' TERM; trap 'exit 129' HUP
if command -v sha256sum >/dev/null 2>&1; then SHA="sha256sum"; else SHA="shasum -a 256"; fi
bad=0

echo "== $(date -u '+%Y-%m-%d %H:%M:%S UTC') reproduce.sh"
echo "== input"
$SHA "$IN"
echo "lines: $(gzip -dc "$IN" | wc -l | tr -d ' ')"

echo "== self-test"
python3 selftest.py > "$T/selftest.txt" 2>&1; st=$?
tail -n 1 "$T/selftest.txt"
[ "$st" -eq 0 ] || { echo "MISMATCH self-test exit $st"; bad=$((bad+1)); }
if cmp -s "$T/selftest.txt" sample-run/selftest.txt; then echo "same      selftest.txt"; else echo "MISMATCH  selftest.txt"; bad=$((bad+1)); fi

echo "== mutation run"
python3 mutants.py > "$T/mutants.txt" 2>&1; mt=$?
tail -n 1 "$T/mutants.txt"
[ "$mt" -eq 0 ] || { echo "MISMATCH mutation run exit $mt"; bad=$((bad+1)); }
if cmp -s "$T/mutants.txt" sample-run/mutants.txt; then echo "same      mutants.txt"; else echo "MISMATCH  mutants.txt"; bad=$((bad+1)); fi

echo "== parse (three PYTHONHASHSEED values) and compare with sample-run/"
for h in 1 2 3; do
  mkdir "$T/$h"
  PYTHONHASHSEED=$h python3 txdisputes.py parse "$IN" --name events.txt.gz \
    --json "$T/$h/result.json" --rounds "$T/$h/rounds.csv.gz" \
    --disputes "$T/$h/disputes.csv" --report "$T/$h/REPORT.md" \
    --source "Source file=\`debug.log-20261223-150002\` (rotated, not compressed), postfiatd 1.0.9, testnet" \
    --source "Source file size=113400655 bytes, 465491 lines" \
    --source "Source file SHA-256=\`f6bcd28934f26b3dbabd310080fe0b743e888923465d112f2f354da71b8bf7ea\`" \
    --source "Extract read by the tool=\`sample-run/events.txt.gz\`, 54924 lines, SHA-256 of the unpacked text \`6a1cae3f3db2e2307787afc27bfb88ec48b6db8a53dfc4851271b96f244ced91\`" \
    --section "Host command and what it printed=sample-run/host-read.txt" \
    --section "Second count with awk=sample-run/awk-counts.txt" \
    --section "Test results=sample-run/tests.txt" > "$T/$h/stdout.txt" || bad=$((bad+1))
  [ "$h" -eq 1 ] && cat "$T/$h/stdout.txt"
  for f in result.json rounds.csv.gz disputes.csv REPORT.md; do
    if [ -s "$T/$h/$f" ] && cmp -s "$T/$h/$f" "sample-run/$f"; then
      echo "same      run $h  $f"
    else
      echo "MISMATCH  run $h  $f"; bad=$((bad+1))
    fi
  done
done
(cd "$T/1" && $SHA result.json rounds.csv.gz disputes.csv REPORT.md)
echo "unpacked text: $(gzip -dc "$IN" | $SHA | cut -d' ' -f1)"

echo "== second count (awk) against sample-run/awk-counts.txt and result.json"
gzip -dc "$IN" | awk -f second-opinion.awk > "$T/awk.txt"
python3 json-counts.py "$T/1/result.json" > "$T/json.txt"
cat "$T/awk.txt"
if cmp -s "$T/awk.txt" sample-run/awk-counts.txt; then echo "same      awk-counts.txt"; else echo "MISMATCH  awk-counts.txt"; bad=$((bad+1)); fi
if cmp -s "$T/awk.txt" "$T/json.txt"; then echo "same      awk figures = result.json figures ($(wc -l < "$T/awk.txt" | tr -d ' ') of them)"; else echo "MISMATCH  awk figures and result.json"; diff "$T/awk.txt" "$T/json.txt"; bad=$((bad+1)); fi

echo "== test results quoted in the report"
grep -c "^selftest.py: $(tail -n 1 "$T/selftest.txt")\$" sample-run/tests.txt | sed 's/^1$/same      self-test line in tests.txt/; s/^0$/MISMATCH  self-test line in tests.txt/'
grep -c "^mutants.py: $(tail -n 1 "$T/mutants.txt")\$" sample-run/tests.txt | sed 's/^1$/same      mutation line in tests.txt/; s/^0$/MISMATCH  mutation line in tests.txt/'
grep -q "^selftest.py: $(tail -n 1 "$T/selftest.txt")\$" sample-run/tests.txt || bad=$((bad+1))
grep -q "^mutants.py: $(tail -n 1 "$T/mutants.txt")\$" sample-run/tests.txt || bad=$((bad+1))

echo "== result: $bad mismatches"
[ "$bad" -eq 0 ]
