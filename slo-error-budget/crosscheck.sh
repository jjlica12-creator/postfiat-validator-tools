#!/usr/bin/env bash
# crosscheck.sh - independent recomputation of validator_slo.py's key figures with
# different endpoints / RPC methods and curl + jq + awk only (no Python). Read-only.
# Usage: PF_VALIDATOR_KEY=<master pubkey> [CONTAINER=postfiatd] [SLO=0.999] ./crosscheck.sh
set -u
KEY=${PF_VALIDATOR_KEY:?set PF_VALIDATOR_KEY}
CONTAINER=${CONTAINER:-postfiatd}
SLO=${SLO:-0.999}
VHS=${VHS:-https://vhs.testnet.postfiat.org}
PUB=${PUB:-https://rpc.testnet.postfiat.org}
short() { sed -E 's/\bn[1-9A-HJ-NP-Za-km-z]{40,60}\b/<key>/g'; }
step() { echo; echo "### $1"; echo "\$ $2" | short; }

echo "crosscheck.sh  $(date -u +%FT%TZ)  key=${KEY:0:6}…${KEY: -4}  SLO=$SLO"

step "A. VHS network list endpoint (not the per-validator endpoint the tool reads)" \
     "curl -s $VHS/v1/network/validators | jq '.validators[] | select(.validation_public_key==\"$KEY\") | {agreement_1h,agreement_24h,agreement_30day}'"
curl -s --max-time 30 "$VHS/v1/network/validators" \
  | jq -c --arg k "$KEY" '.validators[] | select(.validation_public_key==$k) | {agreement_1h,agreement_24h,agreement_30day}'
echo "exit=${PIPESTATUS[0]}"

step "B. recompute 30d burn rate and budget from A with awk" \
     "... | jq -r '.agreement_30day | \"\\(.missed) \\(.total)\"' | awk"
curl -s --max-time 30 "$VHS/v1/network/validators" \
  | jq -r --arg k "$KEY" '.validators[] | select(.validation_public_key==$k) | .agreement_30day | "\(.missed) \(.total)"' \
  | awk -v slo="$SLO" '{a=$2*(1-slo); printf "missed=%d total=%d sli=%.6f burn=%.3f allowed=%.1f used_pct=%.1f remaining=%.1f\n",$1,$2,1-$1/$2,($1/$2)/(1-slo),a,100*$1/a,a-$1}'

step "C. UTC-day reports: last 30 complete days, jq sum + days with misses" \
     "curl -s $VHS/v1/network/validator/$KEY/reports | jq <window filter>"
TODAY=$(date -u +%F); FROM=$(date -u -d "$TODAY -30 days" +%F)
curl -s --max-time 30 "$VHS/v1/network/validator/$KEY/reports" \
  | jq -r --arg from "$FROM" --arg to "$TODAY" '[.reports[] | select(.date[:10] >= $from and .date[:10] < $to)]
      | "days=\(length) missed=\(map(.missed|tonumber)|add) total=\(map(.total|tonumber)|add) from=\($from) to<\($to)",
        (sort_by(.date)[] | select((.missed|tonumber) > 0) | "  \(.date[:10]) missed=\(.missed) total=\(.total)")'

step "D. server_state (different RPC method than the tool's server_info), admin port via docker exec" \
     "sudo docker exec $CONTAINER curl -s localhost:5005 -d '{\"method\":\"server_state\"}' | jq '.result.state | {server_state, server_state_duration_us, uptime, state_accounting}'"
sudo docker exec "$CONTAINER" curl -s --max-time 10 localhost:5005 -d '{"method":"server_state"}' \
  | jq -c '.result.state | {server_state, server_state_duration_us, uptime,
      full_us: (.state_accounting.full.duration_us|tonumber),
      sum_us: ([.state_accounting[].duration_us|tonumber]|add)}
      | . + {sli_since_start: (.full_us / .sum_us)}'

step "E. validated ledger: local 'ledger' RPC vs public RPC 'ledger' (different method than server_info)" \
     "ledger_index validated on both"
L=$(sudo docker exec "$CONTAINER" curl -s --max-time 10 localhost:5005 -d '{"method":"ledger","params":[{"ledger_index":"validated"}]}' | jq -r '.result.ledger_index')
P=$(curl -s --max-time 15 "$PUB" -d '{"method":"ledger","params":[{"ledger_index":"validated"}]}' | jq -r '.result.ledger_index')
echo "local=$L public=$P lag=$((P - L))"
