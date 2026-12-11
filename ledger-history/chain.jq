[.[] | select(.method=="ledger" and .url=="http://127.0.0.1:5005" and .result!=null)
 | {s:(.result.ledger.ledger_index|tonumber), h:.result.ledger_hash, p:.result.ledger.parent_hash}]
| sort_by(.s) | . as $a
| [range(1; length) | select($a[.].s == $a[.-1].s + 1) | ($a[.].p == $a[.-1].h)]
| "jq cross-check: links=\(length) intact=\(map(select(.))|length) broken=\(map(select(.|not))|length) first=\($a[0].s) last=\($a[-1].s)"
