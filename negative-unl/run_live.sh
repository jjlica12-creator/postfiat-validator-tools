#!/bin/bash
# Read-only live run on a validator host. Reads server_info, validators, the NegativeUNL
# ledger object and a few ledger headers through the admin RPC inside the container, runs
# the checker and cross-checks its figures with jq on the raw replies. Nothing in the
# container or its configuration is changed.
# Usage: run_live.sh [container]
# The raw replies hold full validator keys and are deleted at the end; bundle.json,
# report.txt and result.json hold short key ids only and are kept in the run folder.
CONTAINER="${1:-postfiatd}"
HERE="$(cd "$(dirname "$0")" && pwd)"
RUN="$HERE/run-$(date -u +%Y%m%dT%H%M%SZ)"
INDEX=2E8A59AA9D3B5B186B0B9E0F62E6C02587CA74A4D778938E957B6357D364B244
umask 077
mkdir -p "$RUN" || exit 4
cd "$RUN" || exit 4
trap 'rm -f "$RUN"/raw_*.json' EXIT
trap 'exit 130' INT; trap 'exit 143' TERM; trap 'exit 129' HUP
run() { printf '$'; printf ' %q' "$@"; printf '\n'; "$@"; local rc=$?; echo "exit=$rc"; return $rc; }
state() { sudo docker inspect -f 'StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}} Status={{.State.Status}} Pid={{.State.Pid}}' "$CONTAINER"; }
rpc() { # output file, request body
  printf '%s\n' "\$ sudo docker exec $CONTAINER curl -s localhost:5005 -d '$2' > $1"
  sudo docker exec "$CONTAINER" curl -s localhost:5005 -d "$2" > "$1"; echo "exit=$?"; }

echo "== start"; run date -u
echo "== tool files"; (cd "$HERE" && run sha256sum nunl.py refs.json RUNBOOK.md run_live.sh)
echo "== container state before"; echo '$ sudo docker inspect -f "StartedAt=.. RestartCount=.. Status=.. Pid=.." '"$CONTAINER"; state | tee state_before.txt
echo "== read-only calls (admin RPC inside the container)"
rpc raw_server_info.json '{"method":"server_info"}'
SEQ=$(jq -r '.result.info.validated_ledger.seq' raw_server_info.json)
echo "validated ledger: $SEQ"
rpc raw_validators.json '{"method":"validators"}'
rpc raw_nunl.json "{\"method\":\"ledger_entry\",\"params\":[{\"index\":\"$INDEX\",\"ledger_index\":$SEQ}]}"
HDRS=""
OLDEST=$(jq -r '.result.info.complete_ledgers' raw_server_info.json | sed -e 's/.*,//' -e 's/-.*//')
echo "oldest ledger in the newest range the node holds: $OLDEST"
for L in $SEQ $((SEQ / 256 * 256)) $OLDEST $(jq -r '.result.node.DisabledValidators[]?.DisabledValidator.FirstLedgerSequence' raw_nunl.json); do
  [ -f "raw_header_$L.json" ] && continue
  rpc "raw_header_$L.json" "{\"method\":\"ledger\",\"params\":[{\"ledger_index\":$L}]}"
  HDRS="$HDRS --header raw_header_$L.json"
done
echo "== extract (keys become short ids) and check"
printf '%s\n' "\$ python3 nunl.py extract --validators raw_validators.json --server-info raw_server_info.json --nunl raw_nunl.json$HDRS > bundle.json"
# shellcheck disable=SC2086
python3 "$HERE/nunl.py" extract --validators raw_validators.json --server-info raw_server_info.json --nunl raw_nunl.json $HDRS > bundle.json; echo "exit=$?"
run cat bundle.json
printf '%s\n' '$ python3 nunl.py check bundle.json --json result.json > report.txt; cat report.txt'
python3 "$HERE/nunl.py" check bundle.json --json result.json > report.txt; RC=$?
cat report.txt; echo "exit=$RC"
echo "== cross-check with jq on the raw replies (not computed by the tool)"
MISM=0
xc() { # name, value computed independently, jq path into a result file, result file
  local name="$1" indep="$2" path="$3" file="${4:-result.json}" tool v
  tool=$(jq -r "$path" "$file")
  if [ "$indep" = "$tool" ]; then v=MATCH; else v=MISMATCH; MISM=$((MISM+1)); fi
  echo "$name: independent=$indep tool=$tool $v"; }
V=raw_validators.json; N=raw_nunl.json; I=raw_server_info.json
Q1='.result.trusted_validator_keys | length'
Q2='.result.NegativeUNL // [] | length'
Q3='.result.node.DisabledValidators // [] | length'
Q4='.result.node.DisabledValidators[0].DisabledValidator.FirstLedgerSequence'
Q5='.result.info.validation_quorum'
Q6='.result.validation_quorum'
Q7='(.result.trusted_validator_keys - (.result.NegativeUNL // [])) | length'
Q8='.result.info.pubkey_validator as $me | (.result.NegativeUNL // []) | index($me) != null'
Q9='[.result.node | has("ValidatorToDisable"), has("ValidatorToReEnable")] | map(tostring) | join(",")'
printf '%s\n' "\$ jq '$Q1' $V"; xc unl_size "$(jq "$Q1" $V)" '.figures.unl_size'
printf '%s\n' "\$ jq '$Q2' $V"; xc negative_in_validators_call "$(jq "$Q2" $V)" '.figures.unl_size - .figures.effective_unl'
printf '%s\n' "\$ jq '$Q3' $N"; xc disabled_in_ledger_object "$(jq "$Q3" $N)" '.figures.disabled_count'
if [ "$(jq "$Q3" $N)" -gt 0 ]; then
  FIRST=$(jq "$Q4" $N)
  printf '%s\n' "\$ jq '$Q4' $N"; xc first_ledger_sequence "$FIRST" '.figures.disabled[0].first_ledger_sequence'
  printf '%s\n' "\$ echo \$(($SEQ - $FIRST))"; xc ledgers_disabled "$((SEQ - FIRST))" '.figures.disabled[0].ledgers'
  printf '%s\n' "\$ echo \$(($FIRST % 256))   (0 = a flag ledger)"; echo $((FIRST % 256))
  T1=$(jq '.result.ledger.close_time' "raw_header_$SEQ.json")
  if [ "$(jq 'has("result") and (.result | has("ledger"))' "raw_header_$FIRST.json")" = true ]; then
    T0=$(jq '.result.ledger.close_time' "raw_header_$FIRST.json")
    printf '%s\n' "\$ jq '.result.ledger.close_time' raw_header_$SEQ.json raw_header_$FIRST.json   -> $T1 $T0, difference in seconds"
    xc seconds_disabled "$((T1 - T0))" '.figures.disabled[0].seconds'
    printf '%s\n' "\$ jq -r '.result.ledger.close_time_human' raw_header_$FIRST.json"; jq -r '.result.ledger.close_time_human' "raw_header_$FIRST.json"
  else
    FLAG=$((SEQ / 256 * 256))
    if [ "$(jq 'has("result") and (.result | has("ledger"))' "raw_header_$OLDEST.json")" = true ] && [ "$OLDEST" -lt "$FLAG" ]; then FLAG=$OLDEST; fi
    TF=$(jq '.result.ledger.close_time' "raw_header_$FLAG.json")
    if [ "$FLAG" -eq "$SEQ" ]; then
      echo "no older header than the validated ledger was read: no time estimate in this run"
    else
      printf '%s\n' "\$ jq -r '.result.error' raw_header_$FIRST.json   (the node no longer holds ledger $FIRST, so the time is an estimate)"; jq -r '.result.error' "raw_header_$FIRST.json"
      printf '%s\n' "\$ jq -r '.result.info.complete_ledgers' $I"; jq -r '.result.info.complete_ledgers' $I
      printf '%s\n' "\$ jq '.result.ledger.close_time' raw_header_$SEQ.json raw_header_$FLAG.json   -> $T1 $TF"
      QE="($SEQ - $FIRST) * ($T1 - $TF) / ($SEQ - $FLAG) | round"
      printf '%s\n' "\$ jq -n '$QE'   (ledgers disabled x mean seconds per ledger since ledger $FLAG, the oldest header read)"
      xc seconds_disabled_estimate "$(jq -n "$QE")" '.figures.disabled[0].seconds'
      xc time_is_marked "estimated" '.figures.disabled[0].time'
    fi
  fi
fi
printf '%s\n' "\$ echo \$((256 - $SEQ % 256))"; xc ledgers_to_flag "$((256 - SEQ % 256))" '.figures.ledgers_to_flag'
printf '%s\n' "\$ jq '$Q5' $I"; xc quorum_server_info "$(jq "$Q5" $I)" '.figures.quorum_reported'
printf '%s\n' "\$ jq '$Q6' $V"; xc quorum_validators_call "$(jq "$Q6" $V)" '.figures.quorum_validators_call'
printf '%s\n' "\$ jq '$Q7' $V"; xc counting_validators "$(jq "$Q7" $V)" '.figures.effective_unl'
EFF=$(jq "$Q7" $V); UNL=$(jq "$Q1" $V)
QA="[($EFF * 0.67 | ceil), ($UNL * 0.6 | ceil)] | max"
printf '%s\n' "\$ jq -n '$QA'   (plain decimal arithmetic)"; xc quorum_by_rule "$(jq -n "$QA")" '.figures.quorum_expected'
printf '%s\n' "\$ jq -n --slurpfile i $I --slurpfile v $V '\$i[0].result.info.pubkey_validator as \$me | (\$v[0].result.NegativeUNL // []) | index(\$me) != null'"
OWN=$(jq -n --slurpfile i $I --slurpfile v $V '$i[0].result.info.pubkey_validator as $me | ($v[0].result.NegativeUNL // []) | index($me) != null')
xc own_key_disabled "$OWN" '[.rules[] | select(.[0] == "own_key")][0][1] == "FAIL"'
printf '%s\n' "\$ jq -n --slurpfile i $I --slurpfile v $V '\$i[0].result.info.pubkey_validator as \$me | \$v[0].result.trusted_validator_keys | index(\$me) != null'   (own key on the UNL)"
jq -n --slurpfile i $I --slurpfile v $V '$i[0].result.info.pubkey_validator as $me | $v[0].result.trusted_validator_keys | index($me) != null'
if [ "$(jq "$Q3" $N)" -gt 0 ]; then
  printf '%s\n' "\$ jq -r '$Q9' $N   (pending ToDisable, ToReEnable)"
  xc pending "$(jq -r "$Q9" $N)" '[(.figures.to_disable != null), (.figures.to_reenable != null)] | map(tostring) | join(",")'
fi
echo "cross-check mismatches=$MISM"
echo "== control: the cross-check must report a changed figure"
jq '.figures.unl_size += 1' result.json > tampered.json
SAVE=$MISM; MISM=0
xc unl_size "$(jq "$Q1" $V)" '.figures.unl_size' tampered.json
echo "control mismatches=$MISM (expected 1)"; CTRL=$MISM; MISM=$SAVE; rm -f tampered.json
echo "== full keys and addresses in the files that are kept (count of lines per file)"
PAT='\bn[1-9A-HJ-NP-Za-km-z]{40,}|\b(ED|02|03)[0-9A-F]{64}\b|[0-9]{1,3}(\.[0-9]{1,3}){3}'
printf '%s\n' "\$ grep -c -E '$PAT' bundle.json report.txt result.json"
grep -c -E "$PAT" bundle.json report.txt result.json
printf '%s\n' "\$ grep -c -E '$PAT' raw_validators.json raw_nunl.json   (control: the raw replies do hold keys)"
grep -c -E "$PAT" raw_validators.json raw_nunl.json
echo "== container state after"; state | tee state_after.txt
run cmp state_before.txt state_after.txt
echo "== output files"; run sha256sum bundle.json report.txt result.json
echo "== raw replies deleted"; rm -f raw_*.json; run ls
echo "== end"; run date -u
echo "SUMMARY check_exit=$RC crosscheck_mismatches=$MISM control_mismatches=$CTRL run_dir=$(basename "$RUN")"
