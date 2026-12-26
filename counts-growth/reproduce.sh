#!/bin/sh
# reproduce.sh - re-derive the sample run from the published input and compare.
#
#   sh reproduce.sh              (run inside this folder; needs python3, awk; about 10 s)
#   sh reproduce.sh --mutants    (also repeats the mutation run; about 5 minutes more)
#
# 1. runs the self-test and compares its output with sample-run/selftest.txt,
# 2. builds the report again in a temporary folder and compares REPORT.md, counters.csv
#    and tool-output.txt byte for byte with sample-run/,
# 3. counts the main figures a second way with awk, compares them with
#    sample-run/awk-counts.txt and with the same columns of counters.csv, and does the
#    same for the sysstat day means against the table in the report,
# 4. checks that every source reference written in NOTE.md is a row of refs.tsv.
# Writes only to a temporary folder, which it removes.  Exit 0 = everything equal.
# (sh check-refs.sh, which needs the network, checks refs.tsv against the tagged source.)
set -u
cd "$(dirname "$0")" || exit 2
T=$(mktemp -d "${TMPDIR:-/tmp}/countsgrowth.XXXXXX") || exit 2
cleanup() { [ -n "$T" ] && [ -d "$T" ] && rm -rf "$T"; }
trap cleanup EXIT; trap 'exit 130' INT; trap 'exit 143' TERM; trap 'exit 129' HUP
bad=0
same() { if cmp -s "$1" "$2"; then echo "same      $3"; else echo "MISMATCH  $3"; bad=$((bad+1)); fi; }

echo "== self-test"
python3 selftest.py > "$T/selftest.txt" 2>&1; st=$?
tail -n 1 "$T/selftest.txt"
[ "$st" -eq 0 ] || { echo "MISMATCH self-test exit $st"; bad=$((bad+1)); }
same "$T/selftest.txt" sample-run/selftest.txt selftest.txt

if [ "${1:-}" = "--mutants" ]; then
    echo "== mutation run"
    python3 mutants.py > "$T/mutants.txt" 2>&1; mt=$?
    tail -n 1 "$T/mutants.txt"
    [ "$mt" -eq 0 ] || { echo "MISMATCH mutation run exit $mt"; bad=$((bad+1)); }
    same "$T/mutants.txt" sample-run/mutants.txt mutants.txt
fi

echo "== report from the saved input"
sh make-report.sh "$T" || { echo "MISMATCH make-report.sh failed"; bad=$((bad+1)); }
same "$T/REPORT.md" sample-run/REPORT.md REPORT.md
same "$T/counters.csv" sample-run/counters.csv counters.csv
same "$T/tool-output.txt" sample-run/tool-output.txt tool-output.txt

echo "== second count with awk"
awk -f second-opinion.awk sample-run/dec19-get_counts.json sample-run/series.jsonl > "$T/awk-counts.txt"
same "$T/awk-counts.txt" sample-run/awk-counts.txt awk-counts.txt
awk -F, 'NR == FNR { if (NF == 6) want[$1] = $0; next }
         ($1 in want) { got = $1 "," $4 "," $5 "," $6 "," $7 "," $8
                        if (got != want[$1]) { print "MISMATCH  " $1 ": awk " want[$1] " / tool " got; bad = 1 }
                        else ok++
                        seen[$1] = 1 }
         END { for (k in want) if (!(k in seen)) { print "MISMATCH  " k ": not in the tool table"; bad = 1 }
               print ok + 0 " rows equal between awk and the tool"; exit bad }' \
    "$T/awk-counts.txt" "$T/counters.csv" || bad=$((bad+1))

awk -f second-opinion-sysstat.awk sample-run/sysstat-memory.txt > "$T/awk-sysstat.txt"
same "$T/awk-sysstat.txt" sample-run/awk-sysstat.txt awk-sysstat.txt
rows=0
while IFS= read -r line; do
    rows=$((rows+1))
    grep -q -x -F -- "$line" "$T/REPORT.md" || { echo "MISMATCH  sysstat day row not in the report: $line"; bad=$((bad+1)); }
done < "$T/awk-sysstat.txt"
echo "$rows sysstat day rows from awk looked up in the report"

echo "== references written in NOTE.md"
grep -o '`[A-Za-z0-9_]*\.[chip]*p* [0-9][0-9]*`' NOTE.md | tr -d '`' | sort -u > "$T/cited.txt"
grep -v '^#' refs.tsv | awk -F'\t' '{ n = split($1, a, "/"); print a[n] " " $2 }' | sort -u > "$T/have.txt"
echo "$(wc -l < "$T/cited.txt" | tr -d ' ') cited in NOTE.md, $(wc -l < "$T/have.txt" | tr -d ' ') rows in refs.tsv"
missing=$(comm -23 "$T/cited.txt" "$T/have.txt" | wc -l | tr -d ' ')
unused=$(comm -13 "$T/cited.txt" "$T/have.txt" | wc -l | tr -d ' ')
echo "cited but not in refs.tsv: $missing, in refs.tsv but not cited: $unused"
[ "$missing" -eq 0 ] && [ "$unused" -eq 0 ] || bad=$((bad+1))

echo "== result: $bad problems"
[ "$bad" -eq 0 ]
