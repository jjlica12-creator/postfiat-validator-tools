#!/bin/sh
# reproduce.sh - re-derive the sample run from the published input and compare.
#
#   sh reproduce.sh            (run inside this folder; needs python3, awk, gzip)
#
# 1. runs the self-test,
# 2. parses sample-run/events.txt.gz into a temporary folder, three times with
#    different PYTHONHASHSEED values, and compares every output byte for byte
#    with the files in sample-run/,
# 3. counts the main figures a second way with awk and compares them with
#    result.json.
# Writes only to a temporary folder, which it removes. Exit 0 = everything equal.
set -u
cd "$(dirname "$0")" || exit 2
IN=sample-run/events.txt.gz
T=$(mktemp -d "${TMPDIR:-/tmp}/ctvotes.XXXXXX") || exit 2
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

echo "== parse (three PYTHONHASHSEED values) and compare with sample-run/"
for h in 1 2 3; do
  mkdir "$T/$h"
  PYTHONHASHSEED=$h python3 ctvotes.py parse "$IN" --name events.txt.gz \
    --json "$T/$h/result.json" --rounds "$T/$h/rounds.csv.gz" \
    --report "$T/$h/REPORT.md" > "$T/$h/stdout.txt" || bad=$((bad+1))
  [ "$h" -eq 1 ] && cat "$T/$h/stdout.txt"
  for f in result.json rounds.csv.gz REPORT.md; do
    if [ -s "$T/$h/$f" ] && cmp -s "$T/$h/$f" "sample-run/$f"; then
      echo "same      run $h  $f"
    else
      echo "MISMATCH  run $h  $f"; bad=$((bad+1))
    fi
  done
done
(cd "$T/1" && $SHA result.json rounds.csv.gz REPORT.md)

echo "== second opinion (awk) against result.json"
gzip -dc "$IN" | awk '
function close_round(   t, distinct, top) {
  n++
  if (n > 1) {                       # the first block started before the file
    rounds++
    if (have) {
      voted++; distinct = 0; top = 0
      for (t in v) { distinct++; if (v[t] > top) top = v[t] }
      if (distinct > 1) nsplit++
      if (v[own] < top) minority++
      if (off != 0) nonzero++
    }
    if (ct > 0) ctrounds++
    ctlines += ct
  }
  have = 0; ct = 0; off = 0; split("", v)
}
$4 ~ /^NetworkOPs:/ && $5 == "Consensus" && $6 == "time" && $7 == "for" { close_round(); next }
$4 !~ /^LedgerConsensus:/ { next }
$5 == "We" && $6 == "closed" && $7 == "at" { own = $8; have = 1; v[own]++; next }
$6 == "time" && $7 == "votes" && $8 == "for" { v[$9] += $5; next }
$5 == "Our" && $6 == "close" && $7 == "offset" { off = $11; next }
$5 == "We" && $6 == "have" && $7 == "TX" && $11 == "CT" { ct++; next }
END { printf "%d %d %d %d %d %d %d\n", rounds, voted, nsplit, minority, nonzero, ctrounds, ctlines }
' > "$T/awk.txt"
python3 - "$T/1/result.json" > "$T/py.txt" <<'PY'
import json, sys
s = json.load(open(sys.argv[1]))
off = s["offset"]["values"]
print(s["rounds"]["used"], s["rounds"]["with_vote_block"], s["time_votes"]["split"],
      s["own_vote"]["minority"], sum(v for k, v in off.items() if k != "0"),
      s["close_time_disagreement"]["rounds_with_line"], s["close_time_disagreement"]["lines"])
PY
A=$(cat "$T/awk.txt"); P=$(cat "$T/py.txt")
echo "fields: rounds, with votes, split, own in minority, offset not 0, rounds with CT line, CT lines"
echo "awk:         $A"
echo "result.json: $P"
if [ -n "$A" ] && [ "$A" = "$P" ]; then echo "same      awk and result.json"; else echo "MISMATCH  awk and result.json"; bad=$((bad+1)); fi

echo "== mismatches: $bad"
[ "$bad" -eq 0 ]
