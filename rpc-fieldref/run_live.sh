#!/usr/bin/env bash
# run_live.sh [RUN_DIR] - one read-only check of REFERENCE.md against the node on this host,
# with every command echoed. Needs python3, and sudo for `docker exec` / `docker inspect`.
# Settings: CONTAINER (default postfiatd), RPC_PORT (default 5005).
set -u
cd "$(dirname "$0")"
RUN="${1:-run-$(date -u +%Y%m%dT%H%M%SZ)}"
CONTAINER="${CONTAINER:-postfiatd}"
LIVE_EXEC="sudo docker exec -i $CONTAINER curl -s -m 10 localhost:${RPC_PORT:-5005} -d @-"
mkdir -p "$RUN"
run() { printf '$'; printf ' %q' "$@"; echo; "$@"; echo "exit=$?"; }
INSPECT='{{.State.Status}} started={{.State.StartedAt}} restarts={{.RestartCount}}'

run date -u
run python3 -V
run sha256sum REFERENCE.md rpc_doctest.py run_live.sh
echo "## before"
run sudo docker inspect -f "$INSPECT" "$CONTAINER" | tee "$RUN/before.txt"
echo "## calls the reference names (nothing else can be sent)"
run python3 rpc_doctest.py paths --reference REFERENCE.md
echo "## live check: 14 read-only calls, every documented field path checked on the unredacted responses"
run python3 rpc_doctest.py check --reference REFERENCE.md --live-exec "$LIVE_EXEC" --save-samples "$RUN/samples" --out "$RUN/live_result.json"
echo "## the redacted, trimmed samples just saved, checked the same way"
run python3 rpc_doctest.py check --reference REFERENCE.md --samples "$RUN/samples" --out "$RUN/samples_result.json"
echo "## same samples again: the result must be the same bytes"
python3 rpc_doctest.py check --reference REFERENCE.md --samples "$RUN/samples" --out "$RUN/samples_result_again.json" > /dev/null
run cmp "$RUN/samples_result.json" "$RUN/samples_result_again.json"
rm -f "$RUN/samples_result_again.json"
echo "## findings written from the two result files"
run python3 rpc_doctest.py report --live "$RUN/live_result.json" --samples "$RUN/samples_result.json" --out "$RUN/FINDINGS.md"
echo "## negative control on the live node: a copy of the reference with one wrong type and one invented field; must exit 1 and name both"
sed -e 's/^| `result.info.peers` | integer |/| `result.info.peers` | string |/' \
    -e '/^| `result.info.peers` /a | `result.info.invented_field` | string | x | y |' REFERENCE.md > "$RUN/REFERENCE-broken.md"
run diff REFERENCE.md "$RUN/REFERENCE-broken.md"
python3 rpc_doctest.py check --reference "$RUN/REFERENCE-broken.md" --live-exec "$LIVE_EXEC" | grep -E '^(MISSING|TYPE_MISMATCH|TOTAL)'
echo "exit=${PIPESTATUS[0]}"
rm -f "$RUN/REFERENCE-broken.md"
echo "## key / address scan of everything the run wrote (each count must be 0; grep exits 1 when it counts 0 lines)"
run bash -c "cat '$RUN'/samples/*.json '$RUN'/*.json '$RUN'/FINDINGS.md | grep -cE 'n[1-9A-HJ-NP-Za-km-z]{40,}'"
run bash -c "cat '$RUN'/samples/*.json '$RUN'/*.json '$RUN'/FINDINGS.md | grep -cE '([0-9]{1,3}\.){3}[0-9]{1,3}'"
run bash -c "cat '$RUN'/samples/*.json '$RUN'/*.json '$RUN'/FINDINGS.md | grep -c \"\$(hostname)\""
echo "## hashes of what the run wrote"
run bash -c "cd '$RUN' && sha256sum live_result.json samples_result.json FINDINGS.md samples/*.json"
echo "## after"
run sudo docker inspect -f "$INSPECT" "$CONTAINER" | tee "$RUN/after.txt"
run cmp "$RUN/before.txt" "$RUN/after.txt"
