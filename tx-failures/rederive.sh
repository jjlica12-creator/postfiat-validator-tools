#!/bin/sh
# rederive.sh: recompute figures of the report with jq straight from raw.json and
# compare them with result.json. Shares no code with txfail.py.
# usage: sh rederive.sh [raw.json] [result.json]     exit status 1 on any mismatch
set -u
raw=${1:-raw.json}
res=${2:-result.json}
bad=0
n=0
F='select(.r != "tesSUCCESS")'

cmp() {
  n=$((n + 1))
  if [ -z "$2" ] || [ -z "$3" ]; then
    echo "DIFF  $1: no value computed (raw.json [$2], result.json [$3])"
    bad=$((bad + 1))
  elif [ "$2" = "$3" ]; then
    echo "OK    $1 = $2"
  else
    echo "DIFF  $1: raw.json gives [$2], result.json says [$3]"
    bad=$((bad + 1))
  fi
}

cmp "ledgers read" "$(jq '.ledgers | length' "$raw")" "$(jq '.window.ledgers' "$res")"
cmp "first and last ledger" "$(jq -r '"\(.ledgers[0].i) \(.ledgers[-1].i)"' "$raw")" \
    "$(jq -r '"\(.window.first_ledger) \(.window.last_ledger)"' "$res")"
cmp "span in seconds" "$(jq '.ledgers[-1].c - .ledgers[0].c' "$raw")" "$(jq '.window.span_seconds' "$res")"
cmp "ledgers with transactions" "$(jq '[.ledgers[] | select((.tx | length) > 0)] | length' "$raw")" \
    "$(jq '.window.ledgers_with_tx' "$res")"
cmp "ledgers with a failed transaction" "$(jq "[.ledgers[] | select([.tx[] | $F] | length > 0)] | length" "$raw")" \
    "$(jq '.window.ledgers_with_failed' "$res")"
cmp "transactions" "$(jq '[.ledgers[].tx[]] | length' "$raw")" "$(jq '.window.tx' "$res")"
cmp "failed transactions" "$(jq "[.ledgers[].tx[] | $F] | length" "$raw")" "$(jq '.window.failed' "$res")"
cmp "count per result code" \
    "$(jq -r '[.ledgers[].tx[].r] | group_by(.) | map("\(.[0])=\(length)") | sort | join(" ")' "$raw")" \
    "$(jq -r '.results | map("\(.code)=\(.count)") | sort | join(" ")' "$res")"
cmp "fees per result code" \
    "$(jq -r '[.ledgers[].tx[]] | group_by(.r) | map("\(.[0].r)=\(map(.f) | add)") | sort | join(" ")' "$raw")" \
    "$(jq -r '.results | map("\(.code)=\(.fee_drops)") | sort | join(" ")' "$res")"
cmp "count per transaction type" \
    "$(jq -r '[.ledgers[].tx[].t] | group_by(.) | map("\(.[0])=\(length)") | sort | join(" ")' "$raw")" \
    "$(jq -r '.types | map("\(.type)=\(.count)") | sort | join(" ")' "$res")"
cmp "failed per transaction type" \
    "$(jq -r "[.ledgers[].tx[]] | group_by(.t) | map(\"\(.[0].t)=\(map($F) | length)\") | sort | join(\" \")" "$raw")" \
    "$(jq -r '.types | map("\(.type)=\(.failed)") | sort | join(" ")' "$res")"
cmp "fees of all transactions" "$(jq '[.ledgers[].tx[].f] | add // 0' "$raw")" "$(jq '.fees.total_drops' "$res")"
cmp "fees of failed transactions" "$(jq "[.ledgers[].tx[] | $F | .f] | add // 0" "$raw")" "$(jq '.fees.failed_drops' "$res")"
cmp "sending accounts" "$(jq '[.ledgers[].tx[].a] | unique | length' "$raw")" "$(jq '.senders.distinct' "$res")"
cmp "sending accounts with a failure" "$(jq "[.ledgers[].tx[] | $F | .a] | unique | length" "$raw")" \
    "$(jq '.senders.with_failures' "$res")"
top=$(jq -r "[.ledgers[].tx[] | $F | .a] | group_by(.) | map({a: .[0], n: length}) | sort_by(-.n, .a) | .[0] | \"\(.a) \(.n)\"" "$raw")
cmp "sender with the most failures" "$top" "$(jq -r '.senders.ranked[0] | "\(.sender) \(.failed)"' "$res")"
B=$(jq '.settings.bucket_ledgers' "$res")
got=$(jq -r --argjson B "$B" ".ledgers[0].i as \$f | [.ledgers[] | [(((.i - \$f) / \$B) | floor), ([.tx[] | $F] | length)]] | group_by(.[0]) | map(map(.[1]) | add) | join(\",\")" "$raw")
want=$(jq -r '.buckets | map(.failed) | join(",")' "$res")
cmp "failed per block of $B ledgers" "$got" "$want"
if [ "$(jq '.repeat | length' "$res")" -gt 0 ]; then
  a=${top% *}
  cmp "top sender: smallest and largest gap in ledgers between failures" \
      "$(jq -r --arg a "$a" "[.ledgers[] | .i as \$i | .tx[] | $F | select(.a == \$a) | \$i] | [range(1; length) as \$k | .[\$k] - .[\$k - 1]] | \"\(min) \(max)\"" "$raw")" \
      "$(jq -r '.repeat[0].ledger_gaps | "\(.min) \(.max)"' "$res")"
  cmp "top sender: sequence numbers first, last, seen" \
      "$(jq -r --arg a "$a" '[.ledgers[].tx[] | select(.a == $a) | .s] | unique | "\(.[0]) \(.[-1]) \(length)"' "$raw")" \
      "$(jq -r '.repeat[0] | "\(.sequence_first) \(.sequence_last) \(.sequences_seen)"' "$res")"
fi
echo "rederive: $n figures compared, mismatches: $bad"
[ "$bad" -eq 0 ]
