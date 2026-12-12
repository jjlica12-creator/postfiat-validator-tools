#!/usr/bin/env bash
# Recompute run count, failure count, last start and longest gap with plain journalctl + grep + awk,
# matching systemd's message TEXT (the audit matches MESSAGE_IDs), then compare with the audit's JSON.
# Read-only. Usage: crosscheck.sh raw.json   (run as a user that may read the journal)
set -uo pipefail
J="$1"; bad=0
since=$(date -u -d "$(jq -r .window_start "$J")" +%s); until=$(date -u -d "$(jq -r .generated_at "$J")" +%s)
printf '%-34s %-15s %-9s %-11s %-21s %s\n' timer "runs j/audit" "fail j/a" "max gap j/a" "last start (journal)" result
while read -r svc runs failed gap last; do
  log=$(journalctl -q --no-pager -o short-unix --since=@"$since" --until=@"$until" _PID=1 UNIT="$svc")
  jr=$(grep -c ': Starting ' <<<"$log"); jf=$(grep -c ': Failed with result ' <<<"$log")
  jg=$(grep ': Starting ' <<<"$log" | awk 'NR>1&&$1-p>m{m=$1-p}{p=$1}END{printf "%.1f",m}')
  jl=$(grep ': Starting ' <<<"$log" | tail -1 | cut -d. -f1); jl=$([ -n "$jl" ] && date -u -d @"$jl" +%FT%TZ || echo null)
  [ "$gap" = null ] && gap=0.0
  gapdiff=$(awk -v a="$jg" -v b="$gap" 'BEGIN{d=a-b;if(d<0)d=-d;print (d<=0.11)?"ok":"no"}')
  if [ "$jr" = "$runs" ] && [ "$jf" = "$failed" ] && [ "$gapdiff" = ok ] && [ "$jl" = "$last" ]; then r=MATCH; else r=DIFF; bad=$((bad+1)); fi
  printf '%-34s %-15s %-9s %-11s %-21s %s\n' "${svc%.service}" "$jr/$runs" "$jf/$failed" "$jg/$gap" "$jl" "$r"
done < <(jq -r '.timers[]|[.service,.runs,.failed,(.longest_gap_s//"null"),(.last_start_journal//"null")]|map(tostring)|join(" ")' "$J")
echo "crosscheck: $bad difference(s)"; [ "$bad" = 0 ]
