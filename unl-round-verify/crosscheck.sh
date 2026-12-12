#!/usr/bin/env bash
# Recompute the key figures of result.json with curl + jq + sha256sum only,
# from freshly downloaded files. No code is shared with unl_round_verify.py.
# usage: crosscheck.sh result.json
set -uo pipefail
RESULT=${1:?usage: crosscheck.sh result.json}
BASE=${BASE:-https://explorer.testnet.postfiat.org/api/scoring}
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
bad=0; rows=0; prev='[]'
echo "round lowest_sel highest_unsel entries exits formula_diffs unl_sha256 result"
for r in $(jq -r '.rounds[]|select(.seats).round' "$RESULT"); do
  if [ "$r" -ge 7 ]; then S=outputs/validator_scores.json; U=outputs/selected_unl.json; else S=scores.json; U=unl.json; fi
  curl -sf --max-time 30 "$BASE/rounds/$r/$S" -o "$T/s" && curl -sf --max-time 30 "$BASE/rounds/$r/$U" -o "$T/u" || { echo "$r download failed"; bad=1; continue; }
  curl -sf --max-time 30 "$BASE/rounds/$r/outputs/final_scores.json" -o "$T/f" || echo null > "$T/f"
  # final scores: published file if there is one, else the model's own score
  jq -c --slurpfile f "$T/f" 'if $f[0] then [$f[0].scores[]|{k:.master_key,s:.final_score}] else [.validator_scores[]|{k:.master_key,s:.score}] end' "$T/s" > "$T/x"
  # formula written again in jq: min(floor((50c+20r+10s+10d+10i)/100), c+25)
  fd=$(jq -r --slurpfile f "$T/f" 'if $f[0] then (INDEX(.validator_scores[];.master_key)) as $v
        | [$f[0].scores[] | . as $p | $v[.master_key] as $m
           | ([((50*$m.consensus+20*$m.reliability+10*$m.software+10*($p.diversity//$m.diversity)+10*$m.identity)/100|floor), $m.consensus+25]|min)
           | select(. != $p.final_score)] | length else "n/a" end' "$T/s")
  got=$(jq -r --slurpfile x "$T/x" --argjson prev "$prev" '.unl as $u | [
        ([$x[0][]|select(.k as $k|$u|index($k))|.s]|min),
        ([$x[0][]|select(.k as $k|$u|index($k)|not)|.s]|max),
        (if $prev==[] then 0 else ($u-$prev|length) end), ($prev-$u|length)]|@tsv' "$T/u")
  want=$(jq -r --argjson r "$r" '.rounds[]|select(.round==$r)|[.lowest_selected,.highest_unselected,(.entries|length),(.exits|length)]|@tsv' "$RESULT")
  sha=$(jq -cS . "$T/u" | tr -d '\n' | sha256sum | cut -c1-64)
  if [ "$r" -ge 7 ]; then pub=$(curl -sf --max-time 30 "$BASE/rounds/$r/outputs/verification_hashes.json" | jq -r .selected_unl_hash)
  else pub=$(curl -sf --max-time 30 "$BASE/rounds/$r/metadata.json" | jq -r '.file_hashes["unl.json"]'); fi
  h=hash_ok; [ "$sha" = "$pub" ] || h=HASH_DIFF
  v=AGREE; { [ "$got" = "$want" ] && [ "$h" = hash_ok ] && { [ "$fd" = 0 ] || [ "$fd" = n/a ]; }; } || { v="DIFFERS(want: $want)"; bad=1; }
  echo "$r" $got "$fd" "${sha:0:12}/$h" "$v"
  prev=$(jq -c .unl "$T/u"); rows=$((rows+1))
done
echo "rows=$rows bad=$bad"
exit $bad
