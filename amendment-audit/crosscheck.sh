#!/usr/bin/env bash
# Independent jq re-count of every number in report.json from the raw snapshots. Usage: bash crosscheck.sh OUTDIR
set -uo pipefail
D=$1; R=$D/report.json; fails=0
row() { # name  independent_value  report_value
  if [ "$2" == "$3" ]; then s=MATCH; else s=MISMATCH; fails=$((fails+1)); fi
  printf '%-34s jq=%-26s report=%-26s %s\n' "$1" "$2" "$3" "$s"; }
F=$D/local_feature.json; L=$D/local_ledger_entry.json; PF=$D/public_feature.json; PL=$D/public_ledger_entry.json
row known_total            "$(jq '.result.features|length' $F)"                                   "$(jq .summary.known_total $R)"
row enabled_per_feature    "$(jq '[.result.features[]|select(.enabled)]|length' $F)"               "$(jq .summary.enabled_per_feature $R)"
row not_enabled            "$(jq '[.result.features[]|select(.enabled|not)]|length' $F)"           "$(jq .summary.not_enabled_per_feature $R)"
row ledger_amendments      "$(jq '.result.node.Amendments|length' $L)"                             "$(jq .summary.ledger_amendments_count $R)"
row ledger_index           "$(jq '.result.ledger_index' $L)"                                       "$(jq .summary.ledger_index $R)"
row majorities             "$(jq '(.result.node.Majorities//[])|length' $L)"                       "$(jq .summary.majorities_count $R)"
row enabled_unsupported    "$(jq '[.result.features[]|select(.enabled and (.supported|not))]|length' $F)" "$(jq '.checks[]|select(.id=="enabled_unsupported")|.items|length' $R)"
row ledger_not_in_feature  "$(jq -n --slurpfile f $F --slurpfile l $L '[$l[0].result.node.Amendments[]|ascii_upcase]-[$f[0].result.features|keys[]|ascii_upcase]|length')" "$(jq '.checks[]|select(.id=="enabled_set_consistency")|.ledger_only|length' $R)"
row feature_not_in_ledger  "$(jq -n --slurpfile f $F --slurpfile l $L '[$f[0].result.features|to_entries[]|select(.value.enabled)|.key]-[$l[0].result.node.Amendments[]]|length')" "$(jq '.checks[]|select(.id=="enabled_set_consistency")|.feature_only|length' $R)"
row supported_not_enabled  "$(jq '[.result.features[]|select((.enabled|not) and .supported)]|length' $F)" "$(jq .summary.supported_not_enabled $R)"
row votes_yes              "$(jq '[.result.features[]|select((.enabled|not) and .supported and .vetoed==false)]|length' $F)" "$(jq '.summary.node_votes.yes//0' $R)"
row votes_vetoed           "$(jq '[.result.features[]|select((.enabled|not) and .supported and .vetoed==true)]|length' $F)"  "$(jq '.summary.node_votes["no (vetoed)"]//0' $R)"
row votes_obsolete         "$(jq '[.result.features[]|select((.enabled|not) and .supported and .vetoed=="Obsolete")]|length' $F)" "$(jq '.summary.node_votes.obsolete//0' $R)"
row max_yes_count          "$(jq '[.result.features[]|select(.enabled|not)|.count//0]|max' $F)"   "$(jq '[.checks[]|select(.id=="supported_not_enabled")|.items[].count//0]|max' $R)"
row amendment_blocked      "$(jq '.result.info.amendment_blocked==true' $D/local_server_info.json)" "$(jq .summary.amendment_blocked $R)"
row public_enabled         "$(jq '[.result.features[]|select(.enabled)]|length' $PF)"              "$(jq .summary.public_enabled_per_feature $R)"
row public_ledger_amends   "$(jq '.result.node.Amendments|length' $PL)"                            "$(jq .summary.public_ledger_amendments_count $R)"
row public_vs_local_ledger "$(jq -n --slurpfile a $L --slurpfile b $PL '($a[0].result.node.Amendments|sort)==($b[0].result.node.Amendments|sort)')" "$(jq '[.checks[]|select(.id=="public_crosscheck")|.ledger_only_local,.ledger_only_public|length]|add==0' $R)"
row public_vs_local_feat   "$(jq -n --slurpfile a $F --slurpfile b $PF '([$a[0].result.features|to_entries[]|select(.value.enabled)|.key]|sort)==([$b[0].result.features|to_entries[]|select(.value.enabled)|.key]|sort)')" "$(jq '[.checks[]|select(.id=="public_crosscheck")|.feature_enabled_only_local,.feature_enabled_only_public|length]|add==0' $R)"
echo "mismatches=$fails"; exit $fails
