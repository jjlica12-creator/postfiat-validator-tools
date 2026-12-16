#!/usr/bin/env bash
# run_live.sh [CONTAINER] [HOURS]
# One read-only live run next to this script: container state before, self-test,
# collect, audit (without and with a known_keys list), cross-check with a tamper
# control, container state after. Prints a transcript without addresses, user names,
# host names or key fingerprints. Needs sudo for the read-only commands.
set -u
C=${1:-postfiatd}; HOURS=${2:-168}
HERE=$(cd "$(dirname "$0")" && pwd); cd "$HERE"
RUN=$HERE/run; mkdir -p "$RUN"; chmod 700 "$RUN"
state() { sudo docker inspect -f 'StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}} Status={{.State.Status}} Pid={{.State.Pid}}' "$C"; }
confsum() { echo "sshd_effective_sha256=$(sudo sshd -T | sha256sum | cut -d' ' -f1)"; echo "ufw_status_sha256=$(sudo ufw status verbose | sha256sum | cut -d' ' -f1)"; }
echo "== run start $(date -u +%Y-%m-%dT%H:%M:%SZ)  python $(python3 -V 2>&1 | cut -d' ' -f2)  tool sha256 $(sha256sum ssh_access_audit.py | cut -d' ' -f1)"
echo "== 1. state before"; state | tee "$RUN/before.txt"; confsum | tee -a "$RUN/before.txt"
echo "== 2. self-test on this host (generated fixtures)"
FX=$(mktemp -d); python3 make_fixtures.py "$FX/fx" | sed -E 's# to .*##'
python3 ssh_access_audit.py selftest "$FX/fx" > "$RUN/selftest.txt"; echo "selftest exit=$?"; tail -n 1 "$RUN/selftest.txt"; echo "PASS lines: $(grep -c '^PASS' "$RUN/selftest.txt")  FAIL lines: $(grep -c '^FAIL' "$RUN/selftest.txt")"
case "$FX" in /tmp/*) rm -rf "$FX";; esac
echo "== 3. collect (read-only commands, $HOURS h window)"
python3 ssh_access_audit.py collect "$RUN/snapshot" --hours "$HOURS" --sudo | sed -E 's#written to .* \(#written to run/snapshot (#'
chmod -R go-rwx "$RUN/snapshot"
echo "== 4. audit, no known_keys list"
python3 ssh_access_audit.py audit "$RUN/snapshot" --json "$RUN/result.json" | tee "$RUN/result.txt"; echo "audit exit=${PIPESTATUS[0]}"
echo "== 5. audit, known_keys list taken from this snapshot (not yet confirmed by the operator)"
python3 ssh_access_audit.py known-keys "$RUN/snapshot" > "$RUN/known_keys.json"; echo "known-keys exit=$? keys=$(grep -c SHA256 "$RUN/known_keys.json")"
python3 ssh_access_audit.py audit "$RUN/snapshot" --config "$RUN/known_keys.json" --json "$RUN/result_known.json" > "$RUN/result_known.txt"; echo "audit exit=$?"
grep -E ' C0[56] |^OVERALL' "$RUN/result_known.txt"
echo "diff of the two results (check lines only):"; diff <(grep -E '^\[' "$RUN/result.txt") <(grep -E '^\[' "$RUN/result_known.txt"); echo "diff exit=$?"
echo "== 6. cross-check with grep/awk"
./crosscheck.sh "$RUN/snapshot" "$RUN/result.json"; echo "crosscheck exit=$?"
echo "== 7. tamper control: 3 numbers changed in a copy of the result"
python3 - "$RUN/result.json" "$RUN/tampered.json" <<'P'
import json, sys
r = json.load(open(sys.argv[1]))
for k in ("accepted", "invalid_user", "sudo_commands"):
    r["counts"][k] += 1
json.dump(r, open(sys.argv[2], "w"))
P
./crosscheck.sh "$RUN/snapshot" "$RUN/tampered.json" | grep -E 'MISMATCH|crosscheck:'; echo "crosscheck exit=${PIPESTATUS[0]}"
rm -f "$RUN/tampered.json"
echo "== 8. state after"; state | tee "$RUN/after.txt"; confsum | tee -a "$RUN/after.txt"
diff "$RUN/before.txt" "$RUN/after.txt" && echo "before == after (diff exit=0): container, effective sshd settings and firewall status unchanged"
echo "== 9. hashes"; (cd "$RUN" && sha256sum result.json result.txt result_known.txt selftest.txt before.txt after.txt)
echo "== run end $(date -u +%Y-%m-%dT%H:%M:%SZ)"
