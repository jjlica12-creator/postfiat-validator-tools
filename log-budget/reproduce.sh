#!/bin/sh
# reproduce.sh - re-derive the sample report from the published counts and compare.
#
#   sh reproduce.sh            (run inside this folder; needs python3)
#
# 1. runs the self-test and the mutant run and compares their output with sample-run/,
# 2. rebuilds REPORT.md from sample-run/result.json and rotation.json, three times
#    with different PYTHONHASHSEED values, and compares it byte for byte,
# 3. adds up result.json a second way (without the tool) and compares the sums
#    with sample-run/awk-counts.txt, which awk made from the raw log file.
# The raw log itself is not published (it names every validator in each round),
# so step 1 is the only place where raw log lines are parsed again.
# Writes only to a temporary folder, which it removes. Exit 0 = everything equal.
set -u
cd "$(dirname "$0")" || exit 2
T=$(mktemp -d "${TMPDIR:-/tmp}/logbudget.XXXXXX") || exit 2
cleanup() { [ -n "$T" ] && [ -d "$T" ] && rm -rf "$T"; }
trap cleanup EXIT; trap 'exit 130' INT; trap 'exit 143' TERM; trap 'exit 129' HUP
if command -v sha256sum >/dev/null 2>&1; then SHA="sha256sum"; else SHA="shasum -a 256"; fi
PYTHONDONTWRITEBYTECODE=1; export PYTHONDONTWRITEBYTECODE
bad=0

echo "== $(date -u '+%Y-%m-%d %H:%M:%S UTC') reproduce.sh"
echo "== self-test"
python3 selftest.py > "$T/selftest.txt" 2>&1; st=$?
tail -n 1 "$T/selftest.txt"
[ "$st" -eq 0 ] || { echo "MISMATCH self-test exit $st"; bad=$((bad+1)); }
if cmp -s "$T/selftest.txt" sample-run/selftest.txt; then echo "same      selftest.txt"; else echo "MISMATCH  selftest.txt"; bad=$((bad+1)); fi

echo "== mutants"
python3 mutants.py > "$T/mutants.txt" 2>&1; mt=$?
tail -n 1 "$T/mutants.txt"
[ "$mt" -eq 0 ] || { echo "MISMATCH mutants exit $mt"; bad=$((bad+1)); }
if cmp -s "$T/mutants.txt" sample-run/mutants.txt; then echo "same      mutants.txt"; else echo "MISMATCH  mutants.txt"; bad=$((bad+1)); fi

echo "== report from result.json (three PYTHONHASHSEED values)"
for h in 1 2 3; do
  PYTHONHASHSEED=$h python3 logbudget.py report sample-run/result.json \
    --rotation sample-run/rotation.json --report "$T/REPORT.$h.md" || bad=$((bad+1))
  if [ -s "$T/REPORT.$h.md" ] && cmp -s "$T/REPORT.$h.md" sample-run/REPORT.md; then
    echo "same      run $h  REPORT.md"
  else
    echo "MISMATCH  run $h  REPORT.md"; bad=$((bad+1))
  fi
done
$SHA sample-run/result.json sample-run/rotation.json sample-run/REPORT.md

echo "== second opinion: result.json added up without the tool, against awk-counts.txt"
python3 - sample-run/result.json > "$T/py.txt" <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))
acc = {}
for row in r["rows"]:
    a = acc.setdefault(row["partition"] + ":" + row["severity"], [0, 0])
    a[0] += row["lines"]
    a[1] += row["bytes"]
for k in sorted(acc):
    print(k, acc[k][0], acc[k][1])
print("TOTAL", r["input"]["lines"], r["input"]["bytes"])
PY
cat "$T/py.txt"
if cmp -s "$T/py.txt" sample-run/awk-counts.txt; then echo "same      result.json sums and awk-counts.txt"; else echo "MISMATCH  result.json sums and awk-counts.txt"; bad=$((bad+1)); fi

echo "== mismatches: $bad"
[ "$bad" -eq 0 ]
