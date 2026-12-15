#!/usr/bin/env bash
# Live read-only run with every command echoed. usage: run_live.sh RUNDIR [container]
set -u
R=${1:?usage: run_live.sh RUNDIR [container]}
C=${2:-postfiatd}
H=$(cd "$(dirname "$0")" && pwd)
run() { printf '$ '; printf '%q ' "$@"; echo; "$@"; echo "exit=$?"; }
INSPECT='{{.State.StartedAt}} restarts={{.RestartCount}} status={{.State.Status}}'
run date -u +%Y-%m-%dT%H:%M:%SZ
run bash -c "sudo docker inspect -f '$INSPECT' $C | tee $R/inspect.before"
run bash -c "ls -l --time-style=+%F_%R /var/log/sysstat | awk '{print \$5, \$6, \$7}'"
run bash -c "python3 $H/memtrend.py selftest | tail -n 1"
run python3 "$H/memtrend.py" collect "$R/data"
run python3 "$H/memtrend.py" analyze "$R/data"
run bash "$H/crosscheck.sh" "$R/data"
echo "--- raw inputs"
run cat "$R/data/snapshot.json"
run cat /proc/pressure/memory
run free -k
run bash -c "wc -l < $R/data/samples.csv; head -n 4 $R/data/samples.csv; tail -n 3 $R/data/samples.csv"
run cat "$R/data/hourly.csv"
echo "--- tamper controls for the cross-check (on copies)"
run bash -c "cp -r $R/data $R/tamper1 && jq '.fit.slope_kb_per_day *= 1.01' $R/data/result.json > $R/tamper1/result.json && bash $H/crosscheck.sh $R/tamper1 | grep -E 'MISMATCH|rc='"
run bash -c "cp -r $R/data $R/tamper2 && sed -i '50s/,[0-9]*,/,999999,/' $R/tamper2/samples.csv && bash $H/crosscheck.sh $R/tamper2 | grep -E 'MISMATCH|rc=' | head -n 4"
echo "--- read-only proof"
run bash -c "sudo docker inspect -f '$INSPECT' $C | tee $R/inspect.after"
run diff -u "$R/inspect.before" "$R/inspect.after"
run bash -c "cd $R && find . -type f -newer inspect.before | sort"
run bash -c "cd $R/data && sha256sum samples.csv snapshot.json hourly.csv result.json result.txt && cd $H && sha256sum memtrend.py crosscheck.sh mutants.py run_live.sh"
