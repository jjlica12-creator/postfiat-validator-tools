#!/usr/bin/env bash
# Recompute the key figures of result.json from freshly downloaded data with
# curl, jq and awk only. No code is shared with quorum_margin.py, and the UNL
# members come from the VHS "unl" flag instead of the published list.
# usage: crosscheck.sh result.json     exit 0 = every row agrees
set -uo pipefail
RESULT=${1:?usage: crosscheck.sh result.json}
VHS=${VHS:-https://vhs.testnet.postfiat.org/v1/network}
RPC=${RPC:-https://rpc.testnet.postfiat.org}
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
q=$(curl -sf --max-time 30 -d '{"method":"server_info"}' "$RPC" | jq -r .result.info.validation_quorum)
curl -sf --max-time 30 "$VHS/validators" | jq -r '.validators[]|select(.unl and .unl!="false")|.master_key' > "$T/keys"
n=$(wc -l < "$T/keys" | tr -d ' ')
until=$(jq -r '.collected[0:10]' "$RESULT")
while read -r key; do
  sleep "${PAUSE:-1}"
  curl -sf --max-time 30 "$VHS/validator/$key/reports" |
    jq -r '.reports[]|[.date[0:10],.missed,.total,.incomplete]|@tsv' >> "$T/rows" || { echo "download failed"; exit 1; }
done < "$T/keys"
# per day: ledgers, sum of misses, validators with a miss, most ledgers with
# >= 2 and >= k missing. The last two are found by plain counting down, not by
# the binary search the Python script uses, starting at sum/k (the answer can be
# larger than the biggest single miss count, so that is not a safe start).
sort "$T/rows" | awk -F'\t' -v n="$n" -v k=$((n-q+1)) -v until="$until" '
  function most(k,  t,i,s){ for(t=int(S/k);t>0;t--){ s=0; for(i=1;i<=c;i++) s+=(m[i]<t?m[i]:t); if(s>=k*t) return t } return 0 }
  function flush(){ if(day!="" && day<until){ if(c==n && !bad && N>0) printf "%s %d %d %d %d %d\n",day,N,S,nz,most(2),most(k); else ins++ } }
  $1!=day { flush(); day=$1; c=0; S=0; nz=0; bad=0; N=$3 }
  { c++; m[c]=$2; S+=$2; if($2>0) nz++; if($3!=N || $4=="true") bad=1 }
  END { flush(); print "insufficient", ins+0 }' > "$T/got"
jq -r '.collected[0:10] as $u | (.days[]|"\(.d) \(.ledgers) \(.missed) \(.peak_missing_max) \(.two_down_max) \(.below_quorum_max)"),
       "insufficient \([.insufficient[]|select(.[0]<$u and .[2]!="not_in_vhs")]|length)"' "$RESULT" > "$T/want"
echo "members=$n quorum=$q can_fail=$((n-q)) | result.json: $(jq -r '"members=\(.unl) quorum=\(.quorum) can_fail=\(.can_fail)"' "$RESULT")"
echo "columns: day ledgers missed validators_with_a_miss two_down_max below_quorum_max"
diff "$T/want" "$T/got" > "$T/diff"; rc=$?
[ "$(jq -r '"\(.unl) \(.quorum)"' "$RESULT")" = "$n $q" ] || rc=1
if [ $rc = 0 ]; then tail -n 6 "$T/got"; else echo "DIFFERENCES (< result.json, > recomputed):"; head -n 20 "$T/diff"; fi
echo "rows_compared=$(wc -l < "$T/want" | tr -d ' ') result=$([ $rc = 0 ] && echo AGREE || echo DIFFERS)"
exit $rc
