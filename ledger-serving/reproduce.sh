#!/bin/sh
# reproduce.sh - re-derive the sample run from the published input and compare.
#
#   sh reproduce.sh            (run inside this folder; needs python3, awk, gzip)
#
# 1. runs the self-test and the mutant run,
# 2. parses sample-run/events.txt.gz into a temporary folder, three times with
#    different PYTHONHASHSEED values, and compares every output byte for byte
#    with the files in sample-run/,
# 3. counts the headline figures a second way with awk and compares them with
#    result.json.
# Writes only to a temporary folder, which it removes. Exit 0 = everything equal.
set -u
cd "$(dirname "$0")" || exit 2
IN=sample-run/events.txt.gz
T=$(mktemp -d "${TMPDIR:-/tmp}/ledgerserving.XXXXXX") || exit 2
cleanup() { [ -n "$T" ] && [ -d "$T" ] && rm -rf "$T"; }
trap cleanup EXIT; trap 'exit 130' INT; trap 'exit 143' TERM; trap 'exit 129' HUP
if command -v sha256sum >/dev/null 2>&1; then SHA="sha256sum"; else SHA="shasum -a 256"; fi
PYTHONDONTWRITEBYTECODE=1; export PYTHONDONTWRITEBYTECODE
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

echo "== mutants"
python3 mutants.py > "$T/mutants.txt" 2>&1; mt=$?
tail -n 1 "$T/mutants.txt"
[ "$mt" -eq 0 ] || { echo "MISMATCH mutants exit $mt"; bad=$((bad+1)); }
if cmp -s "$T/mutants.txt" sample-run/mutants.txt; then echo "same      mutants.txt"; else echo "MISMATCH  mutants.txt"; bad=$((bad+1)); fi

echo "== parse (three PYTHONHASHSEED values) and compare with sample-run/"
for h in 1 2 3; do
  mkdir "$T/$h"
  PYTHONHASHSEED=$h python3 ledgerserving.py parse "$IN" --name events.txt.gz \
    --json "$T/$h/result.json" --peers "$T/$h/peers.csv" \
    --report "$T/$h/REPORT.md" > "$T/$h/stdout.txt" || bad=$((bad+1))
  [ "$h" -eq 1 ] && cat "$T/$h/stdout.txt"
  for f in result.json peers.csv REPORT.md; do
    if [ -s "$T/$h/$f" ] && cmp -s "$T/$h/$f" "sample-run/$f"; then
      echo "same      run $h  $f"
    else
      echo "MISMATCH  run $h  $f"; bad=$((bad+1))
    fi
  done
done
(cd "$T/1" && $SHA result.json peers.csv REPORT.md)

echo "== second opinion (awk) against result.json"
gzip -dc "$IN" | awk '
$7 == "Got" && $8 == "request" {
  req++; asked += $10; ret += $16
  id = $5; gsub(/[^0-9]/, "", id); id += 0
  if (!(id in seen)) { seen[id] = 1; npeers++ }
  pr[id]++
  d = $14; sub(/,/, "", d); if (d == 1) d1++
  s = $1 " " substr($2, 1, 8); ps[s]++
  if ($16 + 0 > big) big = $16 + 0
  next
}
/throws exception/ { exc++; id = $5; gsub(/[^0-9]/, "", id); id += 0; if (!(id in seen)) { seen[id] = 1; npeers++ } }
END {
  for (s in ps) { act++; if (ps[s] > top) top = ps[s] }
  for (id in pr) if (pr[id] > toppeer) toppeer = pr[id]
  printf "%d %d %d %d %d %d %d %d %d %d\n", req, asked, ret, npeers, exc, d1, act, top, toppeer, big
}' > "$T/awk.txt"
python3 - "$T/1/result.json" > "$T/py.txt" <<'PY'
import json, sys
r = json.load(open(sys.argv[1]))
t = r["totals"]
print(t["requests"], t["asked"], t["returned"], t["peers"], r["failures"]["kinds"]["exception"],
      r["depths"].get("1", {}).get("requests", 0), r["bursts"]["active_seconds"],
      r["bursts"]["max"]["requests"], r["peers"][0]["requests"], t["largest_reply"]["returned"])
PY
echo "fields: requests, node IDs asked, nodes returned, peers, exception lines, depth-1 requests, active seconds, busiest second, top peer requests, largest reply"
echo "awk:         $(cat "$T/awk.txt")"
echo "result.json: $(cat "$T/py.txt")"
if cmp -s "$T/awk.txt" "$T/py.txt"; then echo "same      awk and result.json"; else echo "MISMATCH  awk and result.json"; bad=$((bad+1)); fi

echo "== mismatches: $bad"
[ "$bad" -eq 0 ]
