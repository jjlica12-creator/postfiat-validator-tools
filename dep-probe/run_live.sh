#!/usr/bin/env bash
# run_live.sh [RUN_DIR] - one read-only run on a validator host, with every command echoed.
# Needs: python3, curl, jq, openssl, chronyc, and sudo for `docker exec` / `docker inspect`.
set -u
cd "$(dirname "$0")"
RUN="${1:-run-$(date -u +%Y%m%dT%H%M%SZ)}"
mkdir -p "$RUN"
run() { printf '$'; printf ' %q' "$@"; echo; "$@"; echo "exit=$?"; }
INSPECT='{{.State.Status}} started={{.State.StartedAt}} restarts={{.RestartCount}} image={{.Image}}'
# The JSON must stay inside single quotes: dep_probe splits this string like a shell would.
VL="sudo docker exec postfiatd curl -s -m 10 localhost:5005 -d '{\"method\":\"validator_list_sites\"}'"

run date -u
run python3 -V
run sha256sum dep_probe.py selftest.py mutants.py crosscheck.sh run_live.sh
echo "## before"
run sudo docker inspect -f "$INSPECT" postfiatd | tee "$RUN/before.txt"
run sha256sum /etc/resolv.conf /run/systemd/resolve/resolv.conf | tee -a "$RUN/before.txt"
echo "## self-test on this host (last line)"
python3 selftest.py > "$RUN/selftest.txt"; echo "selftest exit=$?"; tail -n 1 "$RUN/selftest.txt"
echo "## collect"
run python3 dep_probe.py collect "$RUN/snap" --vl-cmd "$VL"
run ls -l "$RUN/snap"
echo "## audit"
run python3 dep_probe.py audit "$RUN/snap"
run sha256sum "$RUN"/snap/*
echo "## snapshot files"
for f in meta.json vl_sites.json resolv_stub.txt resolv_upstream.txt chrony_tracking.txt chrony_sources.txt timedatectl.txt; do run cat "$RUN/snap/$f"; done
run jq -c '.endpoints[]' "$RUN/snap/endpoints.json"
echo "## independent cross-check (curl, openssl, jq, chronyc)"
run bash crosscheck.sh "$RUN/snap"
echo "## tamper control: change 3 values in a copy of the snapshot; the cross-check must report 3 MISMATCH"
cp -r "$RUN/snap" "$RUN/tampered"
jq '.endpoints[0].http_status = 418 | .endpoints[1].cert_not_after = "Jan  1 00:00:00 2000 GMT"' "$RUN/snap/endpoints.json" > "$RUN/tampered/endpoints.json"
jq '.validator_sites[0].refresh_interval_min = 99' "$RUN/snap/vl_sites.json" > "$RUN/tampered/vl_sites.json"
bash crosscheck.sh "$RUN/tampered" | grep -E '^MISMATCH|^crosscheck'; echo "exit=${PIPESTATUS[0]}"
echo "## address / key scan of everything the run wrote (must print 0 lines each)"
run bash -c "grep -rnE '([0-9]{1,3}\.){3}[0-9]{1,3}' '$RUN' | grep -v 'selftest.txt' | wc -l"
run bash -c "grep -rnE 'n[1-9A-HJ-NP-Za-km-z]{40,}' '$RUN' | wc -l"
echo "## after"
run sudo docker inspect -f "$INSPECT" postfiatd | tee "$RUN/after.txt"
run sha256sum /etc/resolv.conf /run/systemd/resolve/resolv.conf | tee -a "$RUN/after.txt"
run diff "$RUN/before.txt" "$RUN/after.txt"
run date -u
