#!/bin/bash
# Read-only live run on a validator host. Reads server_info once and takes one
# copy of the current debug.log, runs the checker and cross-checks its figures
# with jq and grep. Nothing in the container or its configuration is changed.
# Usage: run_live.sh [container] [log path in container]
# The raw reply and the log copy stay in the run folder (mode 600); they are not
# for publishing. server_info_extract.json, report.txt and result.json hold no keys.
CONTAINER="${1:-postfiatd}"
LOGPATH="${2:-/var/log/postfiatd/debug.log}"
HERE="$(cd "$(dirname "$0")" && pwd)"
RUN="$HERE/run-$(date -u +%Y%m%dT%H%M%SZ)"
umask 077
mkdir -p "$RUN" || exit 4
cd "$RUN" || exit 4
run() { printf '$'; printf ' %q' "$@"; printf '\n'; "$@"; local rc=$?; echo "exit=$rc"; return $rc; }
state() { sudo docker inspect -f 'StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}} Status={{.State.Status}} Pid={{.State.Pid}}' "$CONTAINER"; }

echo "== start"; run date -u
echo "== tool files"; (cd "$HERE" && run sha256sum statecheck.py states.json REFERENCE.md run_live.sh)
echo "== container state before"; echo '$ sudo docker inspect -f "StartedAt=.. RestartCount=.. Status=.. Pid=.." '"$CONTAINER"; state | tee state_before.txt
echo "== read server_info once (admin RPC inside the container, read-only method)"
printf '%s\n' "\$ sudo docker exec $CONTAINER curl -s localhost:5005 -d '{\"method\":\"server_info\"}' > raw_server_info.json"
sudo docker exec "$CONTAINER" curl -s localhost:5005 -d '{"method":"server_info"}' > raw_server_info.json; echo "exit=$?"
printf '%s\n' '$ python3 statecheck.py extract raw_server_info.json > server_info_extract.json'
python3 "$HERE/statecheck.py" extract raw_server_info.json > server_info_extract.json; echo "exit=$?"
run cat server_info_extract.json
echo "== copy of the current log (read-only)"
printf '%s\n' "\$ sudo docker exec $CONTAINER cat $LOGPATH > snap.log"
sudo docker exec "$CONTAINER" cat "$LOGPATH" > snap.log; echo "exit=$?"
run wc -l snap.log
run head -c 30 snap.log; echo
echo "== check"
printf '%s\n' '$ python3 statecheck.py check server_info_extract.json --log snap.log --json result.json > report.txt; cat report.txt'
python3 "$HERE/statecheck.py" check server_info_extract.json --log snap.log --json result.json > report.txt; RC=$?
cat report.txt; echo "exit=$RC"
echo "== cross-check with jq and grep (computed from the reply and the log, not by the tool)"
MISM=0
xc() { # name, value computed independently, jq path into a result file, result file
  local name="$1" indep="$2" path="$3" file="${4:-result.json}" tool v
  tool=$(jq -r "$path" "$file")
  v=$(jq -n -r --arg a "$indep" --arg b "$tool" 'if (($a|tonumber) - ($b|tonumber) | fabs) <= 0.0000005 then "MATCH" else "MISMATCH" end')
  [ "$v" = MATCH ] || MISM=$((MISM+1))
  echo "$name: independent=$indep tool=$tool $v"; }
E=server_info_extract.json
Q1='[.info.state_accounting[].duration_us | tonumber] | add / 1000000'
Q2='.info.state_accounting.full.transitions | tonumber'
Q3='(.info.state_accounting.full.duration_us | tonumber) * 100 / (([.info.state_accounting[].duration_us | tonumber] | add) - (.info.initial_sync_duration_us | tonumber))'
Q4='(.info.initial_sync_duration_us | tonumber) / 1000000'
Q5='(.info.server_state_duration_us | tonumber) / 1000000'
Q6='(.info.state_accounting.disconnected.transitions | tonumber) - 1'
Q7='(.info.state_accounting.connected.duration_us | tonumber) * 100 / ([.info.state_accounting[].duration_us | tonumber] | add)'
printf '%s\n' "\$ jq '$Q1' $E"; xc total_s "$(jq "$Q1" $E)" '.figures.total_s'
printf '%s\n' "\$ jq '$Q2' $E"; xc full_transitions "$(jq "$Q2" $E)" '.figures.transitions.full'
printf '%s\n' "\$ jq '$Q3' $E   (tool rounds to 6 places)"; xc full_share_after_sync_pct "$(jq "$Q3 * 1000000 | round / 1000000" $E)" '.figures.full_share_after_sync_pct'
printf '%s\n' "\$ jq '$Q4' $E"; xc initial_sync_s "$(jq "$Q4" $E)" '.figures.initial_sync_s'
printf '%s\n' "\$ jq '$Q5' $E"; xc current_stretch_s "$(jq "$Q5" $E)" '.figures.current_stretch_s'
printf '%s\n' "\$ jq '$Q6' $E"; xc disconnects_after_start "$(jq "$Q6" $E)" '.figures.disconnects_after_start'
printf '%s\n' "\$ jq '$Q7' $E   (tool rounds to 4 places)"; xc connected_share_pct "$(jq "$Q7 * 10000 | round / 10000" $E)" '.figures.share_pct.connected'
printf '%s\n' "\$ grep -c -F 'LedgerConsensus:NFO Consensus mode change before=' snap.log"
xc log_mode_lines "$(grep -c -F 'LedgerConsensus:NFO Consensus mode change before=' snap.log)" '.figures.log.mode_lines'
printf '%s\n' "\$ grep -F 'Consensus mode change before=proposing' snap.log | grep -c -v -F 'after=proposing'"
xc log_exits "$(grep -F 'Consensus mode change before=proposing' snap.log | grep -c -v -F 'after=proposing')" '.figures.log.exits'
printf '%s\n' "\$ wc -l < snap.log"; xc log_lines "$(wc -l < snap.log | tr -d ' ')" '.figures.log.lines'
printf '%s\n' "\$ grep -c -F 'STATE->' snap.log   (changes of mode written to this log file)"; grep -c -F 'STATE->' snap.log
echo "cross-check mismatches=$MISM"
echo "== control: the cross-check must report a changed figure"
jq '.figures.transitions.full += 1' result.json > tampered.json
SAVE=$MISM; MISM=0
xc full_transitions "$(jq "$Q2" $E)" '.figures.transitions.full' tampered.json
echo "control mismatches=$MISM (expected 1)"; CTRL=$MISM; MISM=$SAVE; rm -f tampered.json
echo "== keys and addresses in the files meant for publishing (count of lines per file)"
printf '%s\n' "\$ grep -c -E '\\bn[1-9A-HJ-NP-Za-km-z]{40,}|\\br[1-9A-HJ-NP-Za-km-z]{24,34}\\b' server_info_extract.json report.txt result.json"
grep -c -E '\bn[1-9A-HJ-NP-Za-km-z]{40,}|\br[1-9A-HJ-NP-Za-km-z]{24,34}\b' server_info_extract.json report.txt result.json
printf '%s\n' "\$ grep -c -E '\\bn[1-9A-HJ-NP-Za-km-z]{40,}' raw_server_info.json   (control: the raw reply does hold keys)"
grep -c -E '\bn[1-9A-HJ-NP-Za-km-z]{40,}' raw_server_info.json
echo "== container state after"; state | tee state_after.txt
run cmp state_before.txt state_after.txt
echo "== output files"; run sha256sum server_info_extract.json report.txt result.json
echo "== end"; run date -u
echo "SUMMARY check_exit=$RC crosscheck_mismatches=$MISM control_mismatches=$CTRL run_dir=$(basename "$RUN")"
