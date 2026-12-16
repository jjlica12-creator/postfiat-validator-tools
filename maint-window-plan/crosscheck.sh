#!/usr/bin/env bash
# Recompute every number in result.json from the snapshot files with jq + awk only
# (no Python) and compare.  usage: crosscheck.sh SNAPSHOT_DIR [RESULT_DIR]
set -u
D=${1:?snapshot dir}; R=${2:-$D}; bad=0
cmp_num() {  # name, tool value, recomputed value, tolerance
  awk -v n="$1" -v a="$2" -v b="$3" -v t="$4" 'BEGIN{d=a-b; if(d<0)d=-d; ok=(a!="" && a!="null" && d<=t);
    printf "%-9s %-26s tool=%s recomputed=%s\n", (ok?"MATCH":"MISMATCH"), n, a, b; exit(ok?0:1)}' || bad=$((bad+1))
}
v() { jq -r ".values.$1" "$R/result.json"; }
p() { jq -r ".parameters.$1" "$R/result.json"; }
t1=$(jq -r .fetched_at "$D/server_info_1.json"); t2=$(jq -r .fetched_at "$D/server_info_2.json")
q1=$(jq -r .info.validated_ledger.seq "$D/server_info_1.json"); q2=$(jq -r .info.validated_ledger.seq "$D/server_info_2.json")
now=$(p now); start=$(awk -v n="$now" -v s="$(p start_in)" 'BEGIN{printf "%.3f", n+s}')
away=$(awk -v o="$(p outage_seconds)" -v r="$(p resync_seconds)" 'BEGIN{print o+r}')
echo "inputs: t1=$t1 t2=$t2 seq1=$q1 seq2=$q2 now=$now start=$start away=$away"
iv=$(awk -v a="$t1" -v b="$t2" -v c="$q1" -v d="$q2" 'BEGIN{printf "%.4f", (b-a)/(d-c)}')
ivx=$(awk -v a="$t1" -v b="$t2" -v c="$q1" -v d="$q2" 'BEGIN{printf "%.9f", (b-a)/(d-c)}')
cmp_num interval_s "$(v interval_s)" "$iv" 0.00005
cmp_num sample_ledgers "$(v sample_ledgers)" "$((q2-q1))" 0
missed=$(awk -v a="$away" -v i="$ivx" 'BEGIN{x=a/i; m=int(x); if(m<x)m++; print m}')
cmp_num expected_missed "$(v expected_missed)" "$missed" 0
for k in agreement_24h agreement_30day; do
  m=$(jq -r ".record.$k.missed" "$D/vhs.json"); tot=$(jq -r ".record.$k.total" "$D/vhs.json")
  echo "inputs: $k missed=$m total=$tot"
  cmp_num "$k.before" "$(v "$k.before")" "$(awk -v m="$m" -v t="$tot" 'BEGIN{printf "%.6f", 1-m/t}')" 0.0000005
  cmp_num "$k.after" "$(v "$k.after")" "$(awk -v m="$m" -v x="$missed" -v t="$tot" 'BEGIN{printf "%.6f", 1-(m+x)/t}')" 0.0000005
done
pr=$(jq -r .info.last_close.proposers "$D/server_info_2.json"); qu=$(jq -r .info.validation_quorum "$D/server_info_2.json")
echo "inputs: proposers=$pr quorum=$qu"
cmp_num quorum_margin "$(v quorum_margin)" "$((pr-qu))" 0
g=$(p flag_guard)
read -r nf fs <<<"$(awk -v q="$q2" -v t="$t2" -v i="$ivx" -v s="$start" -v g="$g" 'BEGIN{n=(int(q/256)+1)*256; e=t+(n-q)*i;
  while(e<s-g){n+=256; e+=256*i} printf "%d %.1f\n", n, e-s}')"
cmp_num next_flag_ledger "$(v next_flag_ledger)" "$nf" 0
cmp_num flag_seconds_after_start "$(v flag_seconds_after_start)" "$fs" 0.15
# scoring rounds: whole seconds only (jq drops the fraction), so compare to 0.01 h
read -r lastf per <<<"$(jq -r '[.rounds[].input_frozen_at | sub("\\.[0-9]+";"") | sub("\\+00:00$";"Z") | fromdateiso8601] | sort
  | . as $t | [range(1;length) | $t[.]-$t[.-1]] | sort | (if length%2==1 then .[(length-1)/2] else (.[length/2-1]+.[length/2])/2 end) as $m
  | "\($t[-1]) \($m)"' "$D/rounds.json")"
echo "inputs: last round frozen epoch=$lastf median period s=$per"
cmp_num round_period_h "$(v round_period_h)" "$(awk -v p="$per" 'BEGIN{printf "%.3f", p/3600}')" 0.01
cmp_num hours_to_next_round "$(v hours_to_next_round)" "$(awk -v l="$lastf" -v p="$per" -v s="$start" 'BEGIN{printf "%.2f", (l+p-s)/3600}')" 0.01
col=$(jq -r .collected_at "$D/meta.json"); vi=$(jq -r .record.current_index "$D/vhs.json")
echo "inputs: collected_at=$col vhs current_index=$vi"
cmp_num snapshot_age_s "$(v snapshot_age_s)" "$(awk -v s="$start" -v c="$col" 'BEGIN{printf "%.1f", s-c}')" 0.05
cmp_num vhs_lag_ledgers "$(v vhs_lag_ledgers)" "$(awk -v a="$q1" -v b="$vi" 'BEGIN{d=a-b; if(d<0)d=-d; print d}')" 0
echo "crosscheck: mismatches=$bad"
[ "$bad" -eq 0 ]
