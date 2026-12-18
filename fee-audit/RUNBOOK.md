# Runbook: fee escalation or disagreeing fee views

Nothing here needs a restart or a config change. Run the audit, read the non-PASS lines, then:

## Normal picture
`load_ratio` 1.0, `open_fee_multiple` 1.0, queue 0 % full, both views within a few ledgers and
holding the same base fee and reserves as `expected.json`.

## WARN / FAIL on `<src>.load`
The node asks for `load_ratio` times the base fee. Look at the three parts in the same line:
- `load_factor_server` above `load_base`: this node itself is busy. Check CPU, disk wait and
  peer count on the host. It affects transactions sent through this node, not the settings in
  the ledger. If it stays high for several runs, find the load before touching the node.
- `load_factor_fee_escalation` above `load_base`: the open ledger is fuller than its expected
  size. That is demand on the network, not a fault of the node.
- `load_factor_fee_queue` above `load_base`: the queue is full enough to raise the entry fee.
If only the public endpoint shows it, your node is fine; note it and re-run later.

## WARN / FAIL on `<src>.open_ledger_fee` or `<src>.queue`
Demand is higher than one ledger holds. A validator operator changes nothing. Anyone sending
transactions either pays `open_ledger_fee_drops` or lets the transaction wait in the queue.
Re-run every few minutes; escalation that lasts for hours is worth reporting to the network's
operators channel with the result.json numbers.

## FAIL on `base_fee`, `reserve_base` or `reserve_inc`
The ledger's setting is not the value in `expected.json`.
1. Check `views.settings_agree`. PASS means every view has the new value: the validators voted
   a change (fee votes apply at flag ledgers, every 256 ledgers). Confirm it with the network's
   announcement, then update `expected.json`. Compare your own node's vote settings with the
   network's guidance; changing them is a config change, so plan it as maintenance.
2. FAIL there too means only one view has the odd value: go to "views disagree".

## FAIL on `views.settings_agree`, `views.network_id`, or WARN / FAIL on `views.seq_gap`
1. `views.network_id` FAIL: one of the endpoints is on another network. Fix the URL or the
   expectation before reading anything else.
2. `views.seq_gap` high: one side is behind. If it is your node, check its `server_state`,
   `validated_age` and peers; the settings comparison means little until it has caught up.
3. Same ledger range, different settings: the two nodes do not hold the same ledger. Compare
   the ledger hashes in the snapshot for the same sequence number. If they differ, treat it as
   a possible fork: do not restart on a guess, keep the snapshot, and report it.

## WARN on `<src>.consistency`
Two calls were answered at different ledgers and gave different numbers. Run again. If it
repeats, or if it is FAIL (same ledger), keep the snapshot: it is a node bug worth reporting.

## UNKNOWN
The line names what is missing. `local.rpc` lists the failed calls: is the container running,
is the admin port answering? `public.rpc`: the public endpoint is down or blocked; your node's
own checks still stand, re-run later. UNKNOWN is never a pass.

## WARN on `views.build_version`
Informational: different versions can carry different default fee votes.
