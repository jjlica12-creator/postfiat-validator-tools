#!/bin/bash
# Independent cross-check with curl + jq only (no Python). Prints no keys:
# validators are shown as v-<sha256(master key)[:10]>.
V=https://vhs.testnet.postfiat.org/v1/network/validators
L=https://postfiat.org/testnet_vl.json
R=http://127.0.0.1:5005
vid() { printf '%s' "$1" | sha256sum | cut -c1-10 | sed 's/^/v-/'; }
echo "## crosscheck $(date -u +%FT%TZ)"
echo "\$ curl -s $V | jq -c '[.validators[].unl | type] | group_by(.) | map({type: .[0], n: length})'"
curl -s $V > /tmp/cc_vhs.$$.json
jq -c '[.validators[].unl | type] | group_by(.) | map({type: .[0], n: length})' /tmp/cc_vhs.$$.json
echo "\$ jq -c '[.validators[].unl] | group_by(.) | map({value: .[0], n: length})'"
jq -c '[.validators[].unl] | group_by(.) | map({value: .[0], n: length})' /tmp/cc_vhs.$$.json
echo "\$ jq -c '{count: .count, rows: (.validators|length), result: .result}'"
jq -c '{count: .count, rows: (.validators|length), result: .result}' /tmp/cc_vhs.$$.json
echo "\$ curl -s $L | jq -r '.blobs_v2[0].blob // .blob' | base64 -d | jq -c '{sequence, n: (.validators|length)}'"
curl -s $L | jq -r '.blobs_v2[0].blob // .blob' | base64 -d | jq -c '{sequence, n: (.validators|length)}'
echo "\$ for 3 'rpc' rows: curl manifest via node RPC, compare ephemeral_key/domain with VHS signing_key/domain; curl ledger at VHS current_index, compare hash"
for mk in $(jq -r '[.validators[] | select(.unl=="rpc")] | (.[0], .[12], .[24]) | .master_key' /tmp/cc_vhs.$$.json); do
  row=$(jq -c --arg k "$mk" '.validators[] | select(.master_key==$k) | {s: .signing_key, d: .domain, i: .current_index, h: .ledger_hash}' /tmp/cc_vhs.$$.json)
  man=$(curl -s $R -d "{\"method\":\"manifest\",\"params\":[{\"public_key\":\"$mk\"}]}" | jq -c '.result.details | {s: .ephemeral_key, d: .domain}')
  idx=$(echo "$row" | jq -r .i)
  lh=$(curl -s $R -d "{\"method\":\"ledger\",\"params\":[{\"ledger_index\":$idx}]}" | jq -r '.result.ledger.ledger_hash // ("ERR:" + (.result.error // "?"))')
  sk_eq=$( [ "$(echo "$row" | jq -r .s)" = "$(echo "$man" | jq -r .s)" ] && echo true || echo false )
  dm_eq=$( [ "$(echo "$row" | jq -r .d)" = "$(echo "$man" | jq -r .d)" ] && echo true || echo false )
  lh_eq=$( [ "$(echo "$row" | jq -r .h)" = "$lh" ] && echo true || echo false )
  echo "$(vid "$mk") domain=$(echo "$row" | jq -r .d) signing_key_equal=$sk_eq domain_equal=$dm_eq vhs_index=$idx ledger_hash_equal=$lh_eq"
  sleep 0.3
done
echo "\$ curl -s $R -d '{\"method\":\"ledger_entry\",\"params\":[{\"index\":\"2E8A59AA...B244\",\"ledger_index\":\"validated\"}]}' | jq -c '.result | {status, error}'"
curl -s $R -d '{"method":"ledger_entry","params":[{"index":"2E8A59AA9D3B5B186B0B9E0F62E6C02587CA74A4D778938E957B6357D364B244","ledger_index":"validated"}]}' | jq -c '.result | {status, error}'
rm -f /tmp/cc_vhs.$$.json
