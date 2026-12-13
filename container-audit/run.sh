#!/usr/bin/env bash
# run.sh - one read-only audit run on the validator host. Prints every command before its output.
set -u
D=$(mktemp -d /tmp/pfca.XXXXXX); trap 'rm -rf "$D"' EXIT
cp pf_container_audit.py crosscheck.sh "$D"/; cd "$D"
x() { echo "\$ $*"; "$@"; }
echo "== BEFORE (no-change proof)"
x sudo docker inspect -f '{{.Id}} started={{.State.StartedAt}} restarts={{.RestartCount}} image={{.Image}}' postfiatd
echo "== tool"
x sha256sum pf_container_audit.py crosscheck.sh
x python3 --version
echo "== audit (Env dropped inside the script; output = audit.json)"
echo '$ sudo docker inspect postfiatd | sudo python3 pf_container_audit.py - > audit.json; echo rc=$?'
sudo docker inspect postfiatd | sudo python3 pf_container_audit.py - > audit.json; echo "rc=$?"
echo '$ sudo docker inspect postfiatd | sudo python3 pf_container_audit.py - --dump-sanitized > sanitized_inspect.json'
sudo docker inspect postfiatd | sudo python3 pf_container_audit.py - --dump-sanitized > sanitized_inspect.json
echo '$ sudo docker inspect postfiatd | sudo python3 pf_container_audit.py - --format text'
sudo docker inspect postfiatd | sudo python3 pf_container_audit.py - --format text
echo "== cross-check (second method: docker inspect -f + stat, compared with jq)"
x sudo bash crosscheck.sh postfiatd audit.json
echo "== secret scan of outputs"
echo "\$ grep -cE 'Env|VALIDATOR_TOKEN|n[1-9A-HJ-NP-Za-km-z]{40,}|PASSWORD|SECRET|TOKEN' audit.json sanitized_inspect.json"
grep -cE 'Env|VALIDATOR_TOKEN|n[1-9A-HJ-NP-Za-km-z]{40,}|PASSWORD|SECRET|TOKEN' audit.json sanitized_inspect.json
x sha256sum audit.json sanitized_inspect.json
echo "== AFTER (no-change proof)"
x sudo docker inspect -f '{{.Id}} started={{.State.StartedAt}} restarts={{.RestartCount}} image={{.Image}}' postfiatd
echo "== RAW audit.json"; cat audit.json
echo "== RAW sanitized_inspect.json"; cat sanitized_inspect.json
