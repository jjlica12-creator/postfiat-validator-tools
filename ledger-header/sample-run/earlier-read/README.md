# An earlier read of the same node, with 7 ledgers not served

`headers.jsonl` is a read of the same validator 17 minutes before the run in the folder
above (2026-12-21 05:25:09 UTC), made with a hand-typed loop before the tool existed and
reduced with `ledgerhdr.py extract`. The node reported `complete_ledgers` 9088813-9089373
and answered `lgrNotFound` for the first 7 ledgers of that range.

- `report.txt`, `result.json`: `ledgerhdr.py check headers.jsonl --json result.json`.
  Exit 1 (WARN) because of the 7 ledgers; every rule on the 554 served headers is OK.
- `node_log_0525.txt`: every WRN and ERR line the node wrote to `debug.log` in that second
  (11 lines). Seven `NodeFamily:ERR Missing node in ...` lines name the ledger hashes of
  exactly those 7 ledgers, an eighth names ledger 9088819 by number, and one `Ledger:WRN`
  line says the node has no state data root for ledger 9088813. The two `Protocol:WRN`
  lines are a peer asking this node for data it did not have at that moment.
- `compare.sh`, `compare.txt`: the comparison with the later run. The same 7 ledgers were
  served then, 7 of 7 of their hashes are the ones in the log lines, the first ledger
  served earlier names the last of them as its parent, and the 554 headers present in both
  reads are identical.

What is not established: why the node listed ledgers in `complete_ledgers` before it had
their data, and how it got the data in between. Only the log lines and the two reads are
measured.

The read that produced this file is what made the node write those ERR lines. It did not
affect validation: the container state and the node's settings are unchanged in the later
run, and the node kept proposing.
