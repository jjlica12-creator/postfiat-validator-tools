#!/bin/sh
# reproduce.sh - re-derive the sample run from the published snapshots and compare.
#
#   sh reproduce.sh              (run inside this folder; needs python3 and awk; a few seconds)
#   sh reproduce.sh --mutants    (also repeats the mutation run; several minutes more)
#
# 1. runs the self-test and compares its output with sample-run/selftest.txt, and the
#    fixture files it generates with fixture/,
# 2. builds the report again in a temporary folder and compares REPORT.md, the three
#    CSV files and tool-output.txt byte for byte with sample-run/,
# 3. counts the class totals of both snapshots a second way with awk and compares them
#    with sample-run/awk-classes.txt and with the rows of classes.csv,
# 4. checks that the references written in NOTE.md are exactly the rows of refs.tsv.
# Writes only to a temporary folder, which it removes.  Exit 0 = everything equal.
# (sh check-refs.sh, which needs the network, checks refs.tsv against the tagged sources.)
set -u
cd "$(dirname "$0")" || exit 2
T=$(mktemp -d "${TMPDIR:-/tmp}/smapsattr.XXXXXX") || exit 2
cleanup() { [ -n "$T" ] && [ -d "$T" ] && rm -rf "$T"; }
trap cleanup EXIT; trap 'exit 130' INT; trap 'exit 143' TERM; trap 'exit 129' HUP
bad=0
same() { if cmp -s "$1" "$2"; then echo "same      $3"; else echo "MISMATCH  $3"; bad=$((bad+1)); fi; }

echo "== self-test"
python3 selftest.py --keep "$T/fixture" > "$T/selftest.txt" 2>&1; st=$?
tail -n 1 "$T/selftest.txt"
[ "$st" -eq 0 ] || { echo "MISMATCH self-test exit $st"; bad=$((bad+1)); }
same "$T/selftest.txt" sample-run/selftest.txt selftest.txt
for f in a.txt b.txt bare.smaps; do same "$T/fixture/$f" "fixture/$f" "fixture/$f"; done

if [ "${1:-}" = "--mutants" ]; then
    echo "== mutation run"
    python3 mutants.py > "$T/mutants.txt" 2>&1; mt=$?
    tail -n 1 "$T/mutants.txt"
    [ "$mt" -eq 0 ] || { echo "MISMATCH mutation run exit $mt"; bad=$((bad+1)); }
    same "$T/mutants.txt" sample-run/mutants.txt mutants.txt
fi

echo "== report from the saved snapshots"
sh make-report.sh "$T" || { echo "MISMATCH make-report.sh failed"; bad=$((bad+1)); }
for f in REPORT.md classes.csv heaps.csv mappings.csv tool-output.txt; do same "$T/$f" "sample-run/$f" "$f"; done

echo "== second count with awk"
{ awk -f second-opinion.awk sample-run/snap1.txt | sed 's/^/1,/'; awk -f second-opinion.awk sample-run/snap2.txt | sed 's/^/2,/'; } > "$T/awk-classes.txt"
same "$T/awk-classes.txt" sample-run/awk-classes.txt awk-classes.txt
tail -n +2 "$T/classes.csv" > "$T/tool-classes.txt"
same "$T/awk-classes.txt" "$T/tool-classes.txt" "awk rows = tool rows ($(wc -l < "$T/awk-classes.txt" | tr -d ' ') rows)"
for f in a.txt b.txt bare.smaps; do
    python3 smapsattr.py "fixture/$f" --csv "$T/fx.csv" > /dev/null
    awk -f second-opinion.awk "fixture/$f" | sed 's/^/1,/' > "$T/fx-awk.txt"
    tail -n +2 "$T/fx.csv" > "$T/fx-tool.txt"
    same "$T/fx-awk.txt" "$T/fx-tool.txt" "awk rows = tool rows on fixture/$f"
done

echo "== references written in NOTE.md"
grep -o '`[A-Za-z0-9_.]* [0-9][0-9]*`' NOTE.md | tr -d '`' | sort -u > "$T/cited.txt"
grep -v '^#' refs.tsv | awk -F'\t' '{ n = split($2, a, "/"); print a[n] " " $3 }' | sort -u > "$T/have.txt"
echo "$(wc -l < "$T/cited.txt" | tr -d ' ') cited in NOTE.md, $(wc -l < "$T/have.txt" | tr -d ' ') rows in refs.tsv"
missing=$(comm -23 "$T/cited.txt" "$T/have.txt" | wc -l | tr -d ' ')
unused=$(comm -13 "$T/cited.txt" "$T/have.txt" | wc -l | tr -d ' ')
echo "cited but not in refs.tsv: $missing, in refs.tsv but not cited: $unused"
[ "$missing" -eq 0 ] && [ "$unused" -eq 0 ] || bad=$((bad+1))

echo "== result: $bad problems"
[ "$bad" -eq 0 ]
