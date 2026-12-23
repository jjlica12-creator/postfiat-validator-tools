# second-opinion.awk - count the main figures of txdisputes.py a second way.
#
#   gzip -dc sample-run/events.txt.gz | awk -f second-opinion.awk
#
# Written separately from the Python tool: fields are split on spaces, times are
# seconds of the day, nothing is shared with txdisputes.py. A round counts as
# slow from 3.5 s between its start line and its first "Converge cutoff" line.
function tod(s,   t) { split(s, t, ":"); return t[1] * 3600 + t[2] * 60 + t[3] }
function endround(   d, k) {
  if (!open) return
  if (cut >= 0) {
    complete++
    d = cut - start; if (d < 0) d += 86400
    if (ntx > 0) { disputed++; pairs += ntx; if (d >= 3.5) slow_dis++; if (pc > 0) dis_pos++ }
    else if (d >= 3.5) slow_und++
    firstno += fno; firstyes += fyes
    if (notct > 0) notct_rounds++
    if (passes >= 2) multi++
    if (old) old_rounds++
    if (pc > 0) pos_rounds++
    for (k in seen) all[k] = 1
  } else incomplete++
  for (k in seen) delete seen[k]
}
$4 == "NetworkOPs:NFO" && $5 == "Consensus" && $6 == "time" && $7 == "for" {
  endround(); open = 1; started++; start = tod($2); cut = -1
  ntx = 0; fno = 0; fyes = 0; notct = 0; passes = 0; old = 0; pc = 0; next
}
$4 != "LedgerConsensus:NFO" || !open { next }
$5 == "No" && $6 == "change" {
  if ($7 == "(NO)") no++; else if ($7 == "(YES)") yes++
  if (!($9 in seen)) { seen[$9] = 1; ntx++; if ($7 == "(NO)") fno++; else fyes++ }
  next
}
$5 ~ /^Proposers:/ { passes++; next }
$5 == "Position" && $6 == "change:" { pos++; pc++; next }
$5 == "We" && $6 == "have" && $7 == "TX" { notct_lines++; notct++; next }
$5 == "Converge" && $6 == "cutoff" { if (cut < 0) cut = tod($2); next }
$5 == "Consensus" && $6 == "built" && $7 == "old" { old_lines++; old = 1; next }
END {
  endround()
  for (k in all) distinct++
  printf "rounds_started %d\n", started
  printf "rounds_complete %d\n", complete
  printf "rounds_incomplete %d\n", incomplete
  printf "disputed_rounds %d\n", disputed
  printf "disputed_tx_rows %d\n", pairs
  printf "distinct_tx %d\n", distinct
  printf "first_vote_no %d\n", firstno
  printf "first_vote_yes %d\n", firstyes
  printf "nochange_no_lines %d\n", no
  printf "nochange_yes_lines %d\n", yes
  printf "position_change_lines %d\n", pos
  printf "rounds_with_position_change %d\n", pos_rounds
  printf "disputed_rounds_with_position_change %d\n", dis_pos
  printf "not_ct_lines %d\n", notct_lines
  printf "rounds_not_ct %d\n", notct_rounds
  printf "old_ledger_lines %d\n", old_lines
  printf "rounds_built_old %d\n", old_rounds
  printf "rounds_with_two_or_more_passes %d\n", multi
  printf "slow_rounds_disputed %d\n", slow_dis
  printf "slow_rounds_undisputed %d\n", slow_und
}
