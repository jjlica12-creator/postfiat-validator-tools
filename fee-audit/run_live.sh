#!/usr/bin/env bash
# run_live.sh [RUN_DIR] - one read-only run on a validator host, with every command echoed.
# Needs: python3, curl, jq, and sudo for `docker exec` / `docker inspect`.
# Settings: CONTAINER (default postfiatd), PUBLIC_URL (default the Post Fiat testnet public RPC).
set -u
cd "$(dirname "$0")"
RUN="${1:-run-$(date -u +%Y%m%dT%H%M%SZ)}"
CONTAINER="${CONTAINER:-postfiatd}"
PUBLIC_URL="${PUBLIC_URL:-https://rpc.testnet.postfiat.org}"
export LOCAL_EXEC="sudo docker exec -i $CONTAINER curl -s -m 10 localhost:5005 -d @-"
mkdir -p "$RUN"
run() { printf '$'; printf ' %q' "$@"; echo; "$@"; echo "exit=$?"; }
INSPECT='{{.State.Status}} started={{.State.StartedAt}} restarts={{.RestartCount}} image={{.Image}}'

run date -u
run python3 -V
run sha256sum fee_audit.py selftest.py mutants.py crosscheck.sh run_live.sh expected.json
echo "## before"
run sudo docker inspect -f "$INSPECT" "$CONTAINER" | tee "$RUN/before.txt"
echo "## self-test and mutants on this host (last lines)"
python3 selftest.py > "$RUN/selftest.txt"; echo "selftest exit=$?"; tail -n 1 "$RUN/selftest.txt"
python3 mutants.py > "$RUN/mutants.txt"; echo "mutants exit=$?"; tail -n 1 "$RUN/mutants.txt"
echo "## collect (four read-only RPC calls per endpoint)"
run python3 fee_audit.py collect --out "$RUN/snapshot.json" --local-exec "$LOCAL_EXEC" --public-url "$PUBLIC_URL"
echo "## build"
run python3 fee_audit.py build --snapshot "$RUN/snapshot.json" --config expected.json --out "$RUN/result.json"
echo "## rebuild from the saved snapshot: must give the same bytes"
run python3 fee_audit.py build --snapshot "$RUN/snapshot.json" --config expected.json --out "$RUN/result-rebuild.json" > /dev/null
run cmp "$RUN/result.json" "$RUN/result-rebuild.json"
echo "## independent cross-check (jq recomputation, then live curl + jq)"
run bash crosscheck.sh "$RUN/snapshot.json" "$RUN/result.json"
echo "## tamper control: change 3 numbers in a copy of the result; the cross-check must report 3 MISMATCH"
jq '.views.local.fs_base_fee_drops = 12 | .views.public.load_ratio = 3 | .views.local.queue_fill_pct = 50' "$RUN/result.json" > "$RUN/result-tampered.json"
bash crosscheck.sh "$RUN/snapshot.json" "$RUN/result-tampered.json" --offline | grep -E '^MISMATCH|^crosscheck'; echo "exit=${PIPESTATUS[0]}"
echo "## address / key scan of what the run wrote (each count must be 0; grep itself exits 1 when it counts 0 lines)"
run bash -c "cat '$RUN'/snapshot.json '$RUN'/result.json | grep -cE '([0-9]{1,3}\.){3}[0-9]{1,3}'"
run bash -c "cat '$RUN'/snapshot.json '$RUN'/result.json | grep -cE '\"n[1-9A-HJ-NP-Za-km-z]{40,}'"
run bash -c "cat '$RUN'/snapshot.json '$RUN'/result.json | grep -ciE 'pubkey|hostid|\"ports\"|seed|token'"
echo "## after"
run sudo docker inspect -f "$INSPECT" "$CONTAINER" | tee "$RUN/after.txt"
run diff "$RUN/before.txt" "$RUN/after.txt"
run sha256sum "$RUN/snapshot.json" "$RUN/result.json"
run date -u
