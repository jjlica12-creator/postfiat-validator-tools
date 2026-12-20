#!/bin/bash
# Read-only live run. Takes one snapshot of the validator's debug.log, runs the
# checker on it and cross-checks counts with grep. Nothing in the container or
# its configuration is changed. Usage: run_live.sh [container] [log path in container]
# The snapshot stays in the run folder on the host (mode 600) and is not published.
CONTAINER="${1:-postfiatd}"
LOGPATH="${2:-/var/log/postfiatd/debug.log}"
HERE="$(cd "$(dirname "$0")" && pwd)"
RUN="$HERE/run-$(date -u +%Y%m%dT%H%M%SZ)"
umask 077
mkdir -p "$RUN" || exit 3
cd "$RUN" || exit 3
run() { printf '$'; printf ' %q' "$@"; printf '\n'; "$@"; local rc=$?; echo "exit=$rc"; return $rc; }
state() { sudo docker inspect -f 'StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}} Status={{.State.Status}} Pid={{.State.Pid}}' "$CONTAINER"; }

echo "== start"; run date -u
echo "== tool files"; (cd "$HERE" && run sha256sum logguide.py types.json GUIDE.md run_live.sh)
echo "== node build"
sudo docker exec "$CONTAINER" curl -s localhost:5005 -d '{"method":"server_info"}' \
  | python3 -c 'import json,sys; i=json.load(sys.stdin)["result"]["info"]; print("build_version=%s server_state=%s validated_seq=%s" % (i["build_version"], i["server_state"], i["validated_ledger"]["seq"]))'
echo "== container state before"; echo '$ sudo docker inspect -f "StartedAt=.. RestartCount=.. Status=.. Pid=.." '"$CONTAINER"; state | tee state_before.txt
echo "== snapshot (read-only copy of the log)"
echo "\$ sudo docker exec $CONTAINER cat $LOGPATH > snap.log"
sudo docker exec "$CONTAINER" cat "$LOGPATH" > snap.log; echo "exit=$?"
run wc -l snap.log
run sha256sum snap.log
echo "== check"
echo "\$ python3 logguide.py check snap.log --json result.json > report.txt; cat report.txt"
python3 "$HERE/logguide.py" check snap.log --json result.json > report.txt; RC=$?
cat report.txt; echo "exit=$RC"
echo "== cross-check with grep (independent of the tool's patterns: fixed strings)"
tool_count() { python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); print(d[sys.argv[2]] if sys.argv[2] in d else [r["count"] for r in d["types"] if r["id"]==sys.argv[2]][0])' "$1" "$2"; }
MISM=0
xc() { local json="$1" id="$2" needle="$3" g t v
  g=$(grep -c -F -- "$needle" snap.log); t=$(tool_count "$json" "$id")
  if [ "$g" = "$t" ]; then v=MATCH; else v=MISMATCH; MISM=$((MISM+1)); fi
  echo "\$ grep -c -F -- '$needle' snap.log  -> grep=$g tool($id)=$t $v"; }
xc result.json advancing 'LedgerMaster:NFO Advancing accepted ledger to '
xc result.json val_vote 'Validations:NFO RCLValidations: Recording vote with '
xc result.json cnf_val 'LedgerConsensus:NFO CNF Val '
xc result.json time_votes ' time votes for '
xc result.json heartbeat 'NetworkOPs:NFO ConsensusLogger Heartbeat Timer: '
xc result.json consensus_time 'NetworkOPs:NFO Consensus time for #'
W=$(wc -l < snap.log | tr -d ' '); T=$(tool_count result.json lines_total)
if [ "$W" = "$T" ]; then V=MATCH; else V=MISMATCH; MISM=$((MISM+1)); fi
echo "\$ wc -l < snap.log  -> wc=$W tool(lines_total)=$T $V"
echo "cross-check mismatches=$MISM"
echo "== control: the cross-check must report a changed count"
python3 -c 'import json; d=json.load(open("result.json")); [r.__setitem__("count", r["count"]+1) for r in d["types"] if r["id"]=="advancing"]; json.dump(d, open("tampered.json","w"))'
SAVE=$MISM; MISM=0
xc tampered.json advancing 'LedgerMaster:NFO Advancing accepted ledger to '
echo "control mismatches=$MISM (expected 1)"; CTRL=$MISM; MISM=$SAVE; rm -f tampered.json
echo "== masked excerpt of two rounds"
python3 "$HERE/logguide.py" excerpt snap.log --rounds 2 > excerpt_two_rounds.log; echo "exit=$?"
run wc -l excerpt_two_rounds.log
echo "\$ grep -c -E '\\bn[1-9A-HJ-NP-Za-km-z]{40,}|\\br[1-9A-HJ-NP-Za-km-z]{24,34}\\b' excerpt_two_rounds.log report.txt result.json   (count of lines holding a key or an account address)"
grep -c -E '\bn[1-9A-HJ-NP-Za-km-z]{40,}|\br[1-9A-HJ-NP-Za-km-z]{24,34}\b' excerpt_two_rounds.log report.txt result.json
echo "== container state after"; state | tee state_after.txt
run cmp state_before.txt state_after.txt
echo "== output files"; run sha256sum result.json report.txt excerpt_two_rounds.log
echo "== end"; run date -u
echo "SUMMARY check_exit=$RC crosscheck_mismatches=$MISM control_mismatches=$CTRL run_dir=$(basename "$RUN")"
