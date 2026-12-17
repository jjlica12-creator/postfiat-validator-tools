#!/bin/bash
# run_live.sh baseline|later  - read-only live run; prints every command before its output.
# Uses "sudo -n docker" only for docker inspect / docker version. Nothing else needs root.
set -u
cd "$(dirname "$0")"
D="sudo -n docker"
run() { printf '$'; printf ' %q' "$@"; printf '\n'; "$@"; echo "exit=$?"; }
step="${1:?baseline or later}"
run date -u
run python3 --version
run sha256sum host_drift.py selftest.py crosscheck.sh
run sudo -n docker inspect -f 'StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}} Image={{.Image}}' postfiatd
if [ "$step" = baseline ]; then
  echo '$ python3 selftest.py | tail -n 1'; python3 selftest.py | tail -n 1
  run python3 host_drift.py snapshot --out snap-baseline --docker-cmd "$D"
  run sha256sum snap-baseline/snapshot.json
  run bash crosscheck.sh snap-baseline "$D"
  echo '# tamper control: change one file hash and the kernel value in a COPY of the snapshot; the cross-check must fail'
  T=$(mktemp -d); mkdir "$T/snap"
  jq '(.items["fact:kernel.release"].value)="0.0.0-tampered" | (.items["file:/usr/local/bin/postfiat-healthcheck"].sha256)=("0"*64)' snap-baseline/snapshot.json > "$T/snap/snapshot.json"
  echo "\$ bash crosscheck.sh <tampered copy> | grep -v '^MATCH'"; bash crosscheck.sh "$T/snap" "$D" | grep -v '^MATCH'; echo "exit=${PIPESTATUS[0]}"
  rm -rf "$T"
else
  run python3 host_drift.py snapshot --out snap-later --docker-cmd "$D"
  run sha256sum snap-later/snapshot.json
  run bash crosscheck.sh snap-later "$D"
  run python3 host_drift.py compare snap-baseline snap-later --out result --all
  run sha256sum result/result.json result/result.txt
  run jq -c '{verdict,exit_code,counts,baseline_taken_at_utc,current_taken_at_utc}' result/result.json
  run jq -c '.items[]|select(.status!="UNCHANGED")' result/result.json
fi
run sudo -n docker inspect -f 'StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}} Image={{.Image}}' postfiatd
run date -u
