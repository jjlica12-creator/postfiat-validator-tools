#!/bin/bash
# Read-only live run on a validator host. Reads server_info once and takes one copy
# of the current debug.log, runs the checker and cross-checks its figures with jq and
# grep. Nothing in the container or its configuration is changed.
# Usage: run_live.sh [container] [log path in container]
# The raw reply and the log copy are deleted at the end; server_info_extract.json,
# report.txt and result.json hold no keys and are kept in the run folder.
CONTAINER="${1:-postfiatd}"
LOGPATH="${2:-/var/log/postfiatd/debug.log}"
HERE="$(cd "$(dirname "$0")" && pwd)"
RUN="$HERE/run-$(date -u +%Y%m%dT%H%M%SZ)"
umask 077
mkdir -p "$RUN" || exit 4
cd "$RUN" || exit 4
trap 'rm -f "$RUN/raw_server_info.json" "$RUN/snap.log"' EXIT
trap 'exit 130' INT; trap 'exit 143' TERM; trap 'exit 129' HUP
run() { printf '$'; printf ' %q' "$@"; printf '\n'; "$@"; local rc=$?; echo "exit=$rc"; return $rc; }
state() { sudo docker inspect -f 'StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}} Status={{.State.Status}} Pid={{.State.Pid}}' "$CONTAINER"; }

echo "== start"; run date -u
echo "== tool files"; (cd "$HERE" && run sha256sum jqload.py jobs.json REFERENCE.md run_live.sh)
echo "== container state before"; echo '$ sudo docker inspect -f "StartedAt=.. RestartCount=.. Status=.. Pid=.." '"$CONTAINER"; state | tee state_before.txt
echo "== read server_info once (admin RPC inside the container, read-only method)"
printf '%s\n' "\$ sudo docker exec $CONTAINER curl -s localhost:5005 -d '{\"method\":\"server_info\"}' > raw_server_info.json"
sudo docker exec "$CONTAINER" curl -s localhost:5005 -d '{"method":"server_info"}' > raw_server_info.json; echo "exit=$?"
printf '%s\n' '$ python3 jqload.py extract raw_server_info.json > server_info_extract.json'
python3 "$HERE/jqload.py" extract raw_server_info.json > server_info_extract.json; echo "exit=$?"
run cat server_info_extract.json
echo "== one copy of the current log (read-only)"
printf '%s\n' "\$ sudo docker exec $CONTAINER cat $LOGPATH > snap.log"
sudo docker exec "$CONTAINER" cat "$LOGPATH" > snap.log; echo "exit=$?"
run wc -l snap.log
printf '%s\n' '$ head -n 1 snap.log | cut -c1-35; tail -n 1 snap.log | cut -c1-35'
head -n 1 snap.log | cut -c1-35; tail -n 1 snap.log | cut -c1-35
echo "== check"
printf '%s\n' '$ python3 jqload.py check server_info_extract.json --log snap.log --json result.json > report.txt; cat report.txt'
python3 "$HERE/jqload.py" check server_info_extract.json --log snap.log --json result.json > report.txt; RC=$?
cat report.txt; echo "exit=$RC"
echo "== slow-job lines found in the log (job names and times only)"
printf '%s\n' "\$ grep -E ' UTC LoadMonitor:(NFO|WRN) Job: ' snap.log | cut -d' ' -f1-3,5- | head -n 20"
grep -E ' UTC LoadMonitor:(NFO|WRN) Job: ' snap.log | cut -d' ' -f1-3,5- | head -n 20
echo "== cross-check with jq and grep (computed from the reply and the log, not by the tool)"
MISM=0
xc() { # name, value computed independently, jq path into a result file, result file
  local name="$1" indep="$2" path="$3" file="${4:-result.json}" tool v
  tool=$(jq -r "$path" "$file")
  if [ "$indep" = "$tool" ]; then v=MATCH; else v=MISMATCH; MISM=$((MISM+1)); fi
  echo "$name: independent=$indep tool=$tool $v"; }
E=server_info_extract.json
J='.info.load.job_types'
Q1="$J | length"
Q2='.info.load.threads'
Q3="[$J[] | .waiting // 0] | add // 0"
Q4="[$J[] | .in_progress // 0] | add // 0"
Q5="[$J[] | select(.over_target == true)] | length"
Q6='.info.load_factor'
Q7='.info.io_latency_ms'
Q8='.info.jq_trans_overflow | tonumber'
Q9="[$J[] | .job_type] | inside(\$names[0])"
printf '%s\n' "\$ jq '$Q1' $E"; xc listed "$(jq "$Q1" $E)" '.figures.listed'
printf '%s\n' "\$ jq '$Q2' $E"; xc threads "$(jq "$Q2" $E)" '.figures.threads'
printf '%s\n' "\$ jq '$Q3' $E"; xc waiting_total "$(jq "$Q3" $E)" '.figures.waiting_total'
printf '%s\n' "\$ jq '$Q4' $E"; xc in_progress_total "$(jq "$Q4" $E)" '.figures.in_progress_total'
printf '%s\n' "\$ jq '$Q5' $E"; xc over_target_flags "$(jq "$Q5" $E)" '.figures.over_target | length'
printf '%s\n' "\$ jq '$Q6' $E"; xc load_factor "$(jq "$Q6" $E)" '.figures.load_factor'
printf '%s\n' "\$ jq '$Q7' $E"; xc io_latency_ms "$(jq "$Q7" $E)" '.figures.io_latency_ms'
printf '%s\n' "\$ jq '$Q8' $E"; xc jq_trans_overflow "$(jq "$Q8" $E)" '.figures.jq_trans_overflow'
printf '%s\n' "\$ jq --slurpfile names <(jq '[.job_types[].name]' jobs.json) '$Q9' $E   (every listed type is in jobs.json)"
xc all_types_known "$(jq --slurpfile names <(jq '[.job_types[].name]' "$HERE/jobs.json") "$Q9" $E)" '.figures.unknown == []'
printf '%s\n' "\$ wc -l < snap.log"; xc log_lines "$(wc -l < snap.log | tr -d ' ')" '.figures.log.lines'
printf '%s\n' "\$ grep -c -E ' UTC LoadMonitor:NFO Job: .* run: [0-9]+ms wait: [0-9]+ms\$' snap.log"
xc slow_nfo "$(grep -c -E ' UTC LoadMonitor:NFO Job: .* run: [0-9]+ms wait: [0-9]+ms$' snap.log)" '.figures.log.slow_nfo'
printf '%s\n' "\$ grep -c -E ' UTC LoadMonitor:WRN Job: .* run: [0-9]+ms wait: [0-9]+ms\$' snap.log"
xc slow_wrn "$(grep -c -E ' UTC LoadMonitor:WRN Job: .* run: [0-9]+ms wait: [0-9]+ms$' snap.log)" '.figures.log.slow_wrn'
printf '%s\n' "\$ grep -c -F 'Server stalled for' snap.log"
xc stall_lines "$(grep -c -F 'Server stalled for' snap.log)" '.figures.log.stall_lines'
printf '%s\n' "\$ grep -c -F 'Raising local fee (JQ overload)' snap.log"
xc fee_raise_lines "$(grep -c -F 'Raising local fee (JQ overload)' snap.log)" '.figures.log.fee_raise_lines'
printf '%s\n' "\$ grep -c -F 'io_service latency = ' snap.log"
xc io_latency_lines "$(grep -c -F 'io_service latency = ' snap.log)" '.figures.log.io_latency_lines'
echo "cross-check mismatches=$MISM"
echo "== control: the cross-check must report a changed figure"
jq '.figures.listed += 1' result.json > tampered.json
SAVE=$MISM; MISM=0
xc listed "$(jq "$Q1" $E)" '.figures.listed' tampered.json
echo "control mismatches=$MISM (expected 1)"; CTRL=$MISM; MISM=$SAVE; rm -f tampered.json
echo "== keys and addresses in the files that are kept (count of lines per file)"
printf '%s\n' "\$ grep -c -E '\\bn[1-9A-HJ-NP-Za-km-z]{40,}|\\br[1-9A-HJ-NP-Za-km-z]{24,34}\\b|[0-9]{1,3}(\\.[0-9]{1,3}){3}' server_info_extract.json report.txt result.json"
grep -c -E '\bn[1-9A-HJ-NP-Za-km-z]{40,}|\br[1-9A-HJ-NP-Za-km-z]{24,34}\b|[0-9]{1,3}(\.[0-9]{1,3}){3}' server_info_extract.json report.txt result.json
printf '%s\n' "\$ grep -c -E '\\bn[1-9A-HJ-NP-Za-km-z]{40,}' raw_server_info.json   (control: the raw reply does hold keys)"
grep -c -E '\bn[1-9A-HJ-NP-Za-km-z]{40,}' raw_server_info.json
echo "== container state after"; state | tee state_after.txt
run cmp state_before.txt state_after.txt
echo "== output files"; run sha256sum server_info_extract.json report.txt result.json
echo "== raw reply and log copy deleted"; rm -f raw_server_info.json snap.log; run ls
echo "== end"; run date -u
echo "SUMMARY check_exit=$RC crosscheck_mismatches=$MISM control_mismatches=$CTRL run_dir=$(basename "$RUN")"
