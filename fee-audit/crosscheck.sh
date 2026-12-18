#!/usr/bin/env bash
# crosscheck.sh SNAPSHOT RESULT [--offline]
# Independent check of fee_audit.py with jq and curl only (no Python).
#  Part A: recompute every derived number from the snapshot with jq and compare with result.json.
#  Part B: ask both endpoints again with curl and compare the settings (base fee, reserves,
#          network id) with result.json. These change only by validator vote, so a later
#          read must give the same numbers. Skipped with --offline.
# Local endpoint for part B: $LOCAL_EXEC (a command that reads the request on stdin).
# Exit 0 if every line is MATCH, 1 otherwise.
set -u
SNAP="$1"; RES="$2"; MODE="${3:-}"
LOCAL_EXEC="${LOCAL_EXEC:-sudo docker exec -i postfiatd curl -s -m 10 localhost:5005 -d @-}"
bad=0
NUM='^-?[0-9]+(\.[0-9]+)?$'
cmp() { # label, independent value, tool value. Numbers are compared as numbers (1 equals 1.0).
  local same=no
  if [[ "$2" =~ $NUM && "$3" =~ $NUM ]]; then [ "$(jq -n "$2 == $3")" = true ] && same=yes
  elif [ "$2" = "$3" ] && [ -n "$2" ] && [ "$2" != "null" ]; then same=yes; fi
  if [ "$same" = yes ]; then echo "MATCH    $1 = $2"
  else echo "MISMATCH $1: independent=$2 tool=$3"; bad=$((bad+1)); fi
}
HEX='def hex2dec: ascii_downcase | explode | map(if . >= 97 then . - 87 else . - 48 end) | reduce .[] as $d (0; . * 16 + $d);'

echo "## Part A: jq recomputation from $SNAP"
for s in local public; do
  R=".sources.$s.replies"; V=".views.$s"
  cmp "$s fs_base_fee_drops (hex BaseFee -> drops)" \
    "$(jq -r "$HEX $R.ledger_entry.node | if has(\"BaseFeeDrops\") then (.BaseFeeDrops|tonumber) else (.BaseFee|hex2dec) end" "$SNAP")" \
    "$(jq -r "$V.fs_base_fee_drops" "$RES")"
  cmp "$s fs_reserve_base_drops" "$(jq -r "$R.ledger_entry.node | (.ReserveBaseDrops // .ReserveBase) | tonumber" "$SNAP")" "$(jq -r "$V.fs_reserve_base_drops" "$RES")"
  cmp "$s fs_reserve_inc_drops" "$(jq -r "$R.ledger_entry.node | (.ReserveIncrementDrops // .ReserveIncrement) | tonumber" "$SNAP")" "$(jq -r "$V.fs_reserve_inc_drops" "$RES")"
  cmp "$s base_fee_drops (server_state)" "$(jq -r "$R.server_state.state.validated_ledger.base_fee" "$SNAP")" "$(jq -r "$V.base_fee_drops" "$RES")"
  cmp "$s si_base_fee_drops (XRP x 1e6)" "$(jq -r "$R.server_info.info.validated_ledger.base_fee_xrp * 1000000 | round" "$SNAP")" "$(jq -r "$V.si_base_fee_drops" "$RES")"
  cmp "$s si_reserve_base_drops (XRP x 1e6)" "$(jq -r "$R.server_info.info.validated_ledger.reserve_base_xrp * 1000000 | round" "$SNAP")" "$(jq -r "$V.si_reserve_base_drops" "$RES")"
  cmp "$s si_reserve_inc_drops (XRP x 1e6)" "$(jq -r "$R.server_info.info.validated_ledger.reserve_inc_xrp * 1000000 | round" "$SNAP")" "$(jq -r "$V.si_reserve_inc_drops" "$RES")"
  cmp "$s load_ratio (load_factor / load_base)" "$(jq -r "$R.server_state.state | .load_factor / .load_base" "$SNAP")" "$(jq -r "$V.load_ratio" "$RES")"
  cmp "$s open_fee_multiple (open / reference level)" "$(jq -r "$R.fee.levels | (.open_ledger_level|tonumber) / (.reference_level|tonumber)" "$SNAP")" "$(jq -r "$V.open_fee_multiple" "$RES")"
  cmp "$s queue_fill_pct" "$(jq -r "$R.fee | (.current_queue_size|tonumber) / (.max_queue_size|tonumber) * 100" "$SNAP")" "$(jq -r "$V.queue_fill_pct" "$RES")"
  cmp "$s seq" "$(jq -r "$R.server_state.state.validated_ledger.seq" "$SNAP")" "$(jq -r "$V.seq" "$RES")"
done
cmp "views seq_gap (absolute)" \
  "$(jq -r '[.sources.local.replies.server_state.state.validated_ledger.seq, .sources.public.replies.server_state.state.validated_ledger.seq] | (.[0] - .[1]) | if . < 0 then -. else . end' "$SNAP")" \
  "$(jq -r '.checks[] | select(.id=="views.seq_gap") | .observed.seq_gap' "$RES")"
cmp "count of checks = sum of the four grade counts" "$(jq -r '.checks | length' "$RES")" "$(jq -r '.counts | .PASS + .WARN + .FAIL + .UNKNOWN' "$RES")"
cmp "overall = worst grade present (FAIL > UNKNOWN > WARN > PASS)" \
  "$(jq -r '[.checks[].status] | if index("FAIL") then "FAIL" elif index("UNKNOWN") then "UNKNOWN" elif index("WARN") then "WARN" else "PASS" end' "$RES")" \
  "$(jq -r '.overall' "$RES")"

if [ "$MODE" != "--offline" ]; then
  echo "## Part B: live curl + jq read of the settings, compared with $RES"
  URL="$(jq -r '.public_url' "$RES")"
  FS='{"method":"ledger_entry","params":[{"index":"4BC50C9B0D8515D3EAAE1E74B29A95804346C491EE1A95BF25E4AAB854A6A651","ledger_index":"validated"}]}'
  SS='{"method":"server_state"}'
  ask() { if [ "$1" = local ]; then printf '%s' "$2" | $LOCAL_EXEC; else curl -s -m 15 "$URL" -d "$2"; fi; }
  for s in local public; do
    V=".views.$s"
    fs="$(ask $s "$FS")"; ss="$(ask $s "$SS")"
    echo "info     $s live read at validated ledger $(printf '%s' "$ss" | jq -r '.result.state.validated_ledger.seq') (snapshot was at $(jq -r "$V.seq" "$RES"))"
    cmp "$s live FeeSettings base fee" "$(printf '%s' "$fs" | jq -r "$HEX .result.node | if has(\"BaseFeeDrops\") then (.BaseFeeDrops|tonumber) else (.BaseFee|hex2dec) end")" "$(jq -r "$V.fs_base_fee_drops" "$RES")"
    cmp "$s live FeeSettings account reserve" "$(printf '%s' "$fs" | jq -r '.result.node | (.ReserveBaseDrops // .ReserveBase) | tonumber')" "$(jq -r "$V.fs_reserve_base_drops" "$RES")"
    cmp "$s live FeeSettings owner reserve" "$(printf '%s' "$fs" | jq -r '.result.node | (.ReserveIncrementDrops // .ReserveIncrement) | tonumber')" "$(jq -r "$V.fs_reserve_inc_drops" "$RES")"
    cmp "$s live server_state base fee" "$(printf '%s' "$ss" | jq -r '.result.state.validated_ledger.base_fee')" "$(jq -r "$V.base_fee_drops" "$RES")"
    cmp "$s live server_state account reserve" "$(printf '%s' "$ss" | jq -r '.result.state.validated_ledger.reserve_base')" "$(jq -r "$V.reserve_base_drops" "$RES")"
    cmp "$s live server_state owner reserve" "$(printf '%s' "$ss" | jq -r '.result.state.validated_ledger.reserve_inc')" "$(jq -r "$V.reserve_inc_drops" "$RES")"
    cmp "$s live network id" "$(printf '%s' "$ss" | jq -r '.result.state.network_id')" "$(jq -r "$V.network_id" "$RES")"
  done
fi
echo "crosscheck: $bad mismatch(es)"
[ "$bad" -eq 0 ]
