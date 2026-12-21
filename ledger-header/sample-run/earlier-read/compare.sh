#!/bin/bash
# Compares the earlier read (headers.jsonl here, 7 ledgers not served) with the later
# run (../headers.jsonl) and the node's log lines of that second (node_log_0525.txt).
# Needs jq. Run from this folder: bash compare.sh
show() { printf '%s\n' "\$ $1"; }
echo "== the ledgers the earlier read did not get"
show "jq -r 'select(.error) | [.ledger_index, .error] | @tsv' headers.jsonl"
jq -r 'select(.error) | [.ledger_index, .error] | @tsv' headers.jsonl
echo "== the same ledgers in the later run: served, with these ledger hashes"
show "jq -r 'select(.ledger_index >= 9088813 and .ledger_index <= 9088819) | [.ledger_index, .validated, .ledger_hash] | @tsv' ../headers.jsonl"
jq -r 'select(.ledger_index >= 9088813 and .ledger_index <= 9088819) | [.ledger_index, .validated, .ledger_hash] | @tsv' ../headers.jsonl
echo "== how many of those 7 ledger hashes the node's log named as missing in the second of the earlier read"
N=0
for h in $(jq -r 'select(.ledger_index >= 9088813 and .ledger_index <= 9088819) | .ledger_hash' ../headers.jsonl); do
  grep -q "Missing node in $h" node_log_0525.txt && N=$((N+1))
done
echo "ledger hashes named in 'NodeFamily:ERR Missing node in ...' lines: $N of 7"
show "grep -c 'NodeFamily:ERR Missing node' node_log_0525.txt; grep -c 'state data root' node_log_0525.txt"
grep -c 'NodeFamily:ERR Missing node' node_log_0525.txt; grep -c 'state data root' node_log_0525.txt
echo "== the link across the two reads: parent_hash of the first ledger served earlier = ledger_hash of 9088819 read later"
A=$(jq -r 'select(.ledger_index == 9088820) | .parent_hash' headers.jsonl)
B=$(jq -r 'select(.ledger_index == 9088819) | .ledger_hash' ../headers.jsonl)
echo "earlier 9088820.parent_hash=$A"; echo "later   9088819.ledger_hash=$B"; [ "$A" = "$B" ] && echo "LINK MATCH" || echo "LINK MISMATCH"
echo "== headers present in both reads are identical"
show "comm -12 <(grep -v error headers.jsonl | sort) <(sort ../headers.jsonl) | wc -l   (of $(grep -c -v error headers.jsonl) served earlier)"
comm -12 <(grep -v error headers.jsonl | sort) <(sort ../headers.jsonl) | wc -l | tr -d ' '
