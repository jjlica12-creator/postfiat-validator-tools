#!/bin/sh
# crosscheck.sh - recount selftest_results.json without Python: jq for the totals,
# shasum for every recorded file hash, grep for the guide's totals line.
# Usage: sh triage/crosscheck.sh   (from the repo root; needs jq and shasum or sha256sum)
set -u
R=triage/selftest_results.json
G=triage/TRIAGE.md
bad=0
sha() { if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi; }
same() { if [ "$2" = "$3" ]; then echo "MATCH    $1: $2"; else echo "MISMATCH $1: recorded $2, recounted $3"; bad=$((bad+1)); fi; }

same "summary.tools"             "$(jq -r '.summary.tools' $R)"             "$(jq -r '.tools | length' $R)"
same "tool folders on disk"      "$(jq -r '.summary.tools' $R)"             "$(ls -d */ | wc -l | tr -d ' ')"
same "summary.pass"              "$(jq -r '.summary.pass' $R)"              "$(jq -r '[.tools[] | select(.status=="PASS")] | length' $R)"
same "summary.fail"              "$(jq -r '.summary.fail' $R)"              "$(jq -r '[.tools[] | select(.status=="FAIL")] | length' $R)"
same "summary.not_run"           "$(jq -r '.summary.not_run' $R)"           "$(jq -r '[.tools[] | select(.status=="NOT_RUN")] | length' $R)"
same "summary.no_selftest"       "$(jq -r '.summary.no_selftest' $R)"       "$(jq -r '[.tools[] | select(.status=="NO_SELFTEST")] | length' $R)"
same "summary.with_selftest_run" "$(jq -r '.summary.with_selftest_run' $R)" "$(jq -r '[.tools[] | select(.exit_code != null or .status=="TIMEOUT" or .status=="ERROR")] | length' $R)"
same "summary.tests_run_total"   "$(jq -r '.summary.tests_run_total' $R)"   "$(jq -r '[.tools[].tests_run // 0] | add' $R)"
same "summary.tests_failed_total" "$(jq -r '.summary.tests_failed_total' $R)" "$(jq -r '[.tools[].tests_failed // 0] | add' $R)"
same "PASS tools with exit 0 and 0 failed" "$(jq -r '.summary.pass' $R)"    "$(jq -r '[.tools[] | select(.status=="PASS" and .exit_code==0 and .tests_failed==0 and .tests_run>0)] | length' $R)"

n=0
for row in $(jq -r '.tools[] | .tool as $t | ([{f:.selftest_entry, h:.selftest_entry_sha256}] + [.tool_scripts[] | {f:.file, h:.sha256}])[] | select(.f != null and .h != null) | "\($t)/\(.f)=\(.h)"' $R | sort -u); do
  f=${row%%=*}; h=${row##*=}
  if [ "$(sha "$f")" = "$h" ]; then n=$((n+1)); else echo "MISMATCH hash of $f"; bad=$((bad+1)); fi
done
echo "MATCH    file hashes recomputed with shasum: $n files"

for t in $(jq -r '.tools[].tool' $R); do
  want="| \`$t\` |"
  c=$(sed -n '/^## Coverage/,/^## Gaps/p' $G | grep -c -F "$want")
  [ "$c" = "1" ] || { echo "MISMATCH coverage table rows for $t: $c"; bad=$((bad+1)); }
done
echo "MATCH    coverage table has one row for each of $(jq -r '.tools | length' $R) tools (unless a MISMATCH is listed above)"
line="\`tests_run_total\` = $(jq -r '.summary.tests_run_total' $R), \`tests_failed_total\` = $(jq -r '.summary.tests_failed_total' $R)"
if grep -q -F "$line" $G; then echo "MATCH    guide totals line holds: $line"; else echo "MISMATCH guide totals line"; bad=$((bad+1)); fi
for t in $(jq -r '.tools[] | select(.status=="PASS") | .tool' $R); do
  rec=$(jq -r --arg t "$t" '.tools[] | select(.tool==$t) | "| \(.status) | \(.tests_run) | \(.tests_failed) |"' $R)
  sed -n '/^## Coverage/,/^## Gaps/p' $G | grep -F "| \`$t\` |" | grep -q -F "$rec" || { echo "MISMATCH guide row numbers for $t"; bad=$((bad+1)); }
done
echo "MATCH    guide rows of PASS tools show the recorded status, tests run and failed (unless a MISMATCH is listed above)"
echo "crosscheck: $bad mismatch(es)"
[ "$bad" = "0" ]
