#!/bin/sh
# crosscheck.sh - recompute the busiest interval without the Python tool.
# Usage: crosscheck.sh SNAPSHOT_DIR RESULT_DIR
# awk finds, in the raw sadf text, the sample with the highest CPU busy
# (100 - %idle), the highest %steal and the highest await on a real disk.
# jq reads the same three from result.json. Exit 0 when all match.
set -eu
S="${1:?usage: crosscheck.sh SNAPSHOT_DIR RESULT_DIR}"; R="${2:?}"
col() { # col FILE NAME -> column number of NAME in the first header line
    awk -F';' -v n="$2" '/^#/{sub(/^# */,""); for(i=1;i<=NF;i++) if($i==n){print i; exit}}' "$1"
}
ci=$(col "$S/cpu.csv" "%idle"); cs=$(col "$S/cpu.csv" "%steal"); cw=$(col "$S/cpu.csv" "%iowait")
ca=$(col "$S/disk.csv" "await")
A_BUSY=$(awk -F';' -v i="$ci" -v s="$cs" -v w="$cw" '!/^#/ && $4=="-1" && $i!="" {b=100-$i; if(b>m||t==""){m=b;t=$3;st=$s;io=$w}} END{sub(/ UTC/,"",t); printf "%s busy=%.2f steal=%.2f iowait=%.2f", t, m, st, io}' "$S/cpu.csv")
A_STEAL=$(awk -F';' -v s="$cs" '!/^#/ && $4=="-1" && $s!="" {if($s+0>m||t==""){m=$s+0;t=$3}} END{sub(/ UTC/,"",t); printf "%s steal=%.2f", t, m}' "$S/cpu.csv")
A_AWAIT=$(awk -F';' -v a="$ca" '!/^#/ && $4!~/^(loop|ram|zram|sr|fd)[0-9]*$/ && $a!="" {if($a+0>m||t==""){m=$a+0;t=$3}} END{sub(/ UTC/,"",t); printf "%s await=%.2f", t, m}' "$S/disk.csv")
J_BUSY=$(jq -r '.worst_intervals.busy[0] | "\(.ts) busy=\(.busy*100|round/100|tostring) steal=\(.steal) iowait=\(.iowait)"' "$R/result.json")
J_STEAL=$(jq -r '.worst_intervals.steal[0] | "\(.ts) steal=\(.steal)"' "$R/result.json")
J_AWAIT=$(jq -r '.worst_intervals.await[0] | "\(.ts) await=\(.await)"' "$R/result.json")
norm() { # print numbers with two decimals so 4.5 and 4.50 compare equal
    echo "$1" | awk '{out=$1" "$2; for(i=3;i<=NF;i++){split($i,p,"="); out=out sprintf(" %s=%.2f",p[1],p[2])} print out}'
}
rc=0
for pair in "busiest|$A_BUSY|$J_BUSY" "max-steal|$A_STEAL|$J_STEAL" "max-await|$A_AWAIT|$J_AWAIT"; do
    name=${pair%%|*}; rest=${pair#*|}; a=$(norm "${rest%%|*}"); j=$(norm "${rest#*|}")
    if [ "$a" = "$j" ]; then v=MATCH; else v=MISMATCH; rc=1; fi
    echo "$name"; echo "  awk : $a"; echo "  tool: $j"; echo "  $v"
done
echo "samples in cpu.csv (awk): $(awk -F';' '!/^#/ && $4=="-1"' "$S/cpu.csv" | wc -l | tr -d ' ')   interval_count (tool): $(jq .interval_count "$R/result.json")"
exit $rc
