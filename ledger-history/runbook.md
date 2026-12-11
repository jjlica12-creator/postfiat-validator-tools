# Runbook: ledger-history gap or hash mismatch (paper only)

Use this when `ledger_history_check.py run` exits **1** (gap, broken `parent_hash` link or
hash mismatch) or keeps exiting **2** (incomplete). Everything here is read-only. It covers
how to confirm the problem, keep the evidence and escalate it. It deliberately does **not**
cover remediation (resync, deleting the database, restarts). Whether to do any of that is the
operator's decision, made after this runbook.

## 0. Know what is normal

- **The bottom edge moves.** With `online_delete` set, the lowest ledger in `complete_ledgers`
  rises as old ledgers are rotated out.
- **One-off `lgrNotFound` happens.** On a testnet node on Dec 11, 2026, two ledgers inside
  `complete_ledgers` each returned `lgrNotFound` once and then served normally seconds
  later: the bottom ledger, and one 46 above it. The cause wasn't established. A failure that
  succeeds on retry is not a gap. The tool's `--retries` logs each such case under `retries`,
  so a pattern stays visible.
- **A single range is normal** (`8803630-8804235`). Two or more ranges mean a gap.
- **After a restart or resync** a node often holds a short recent range plus an older one,
  with a gap between them, until it backfills (if it backfills at all). A gap that starts right
  at a known restart time is expected. Note it, but don't treat it as corruption.
- A public node usually keeps more history than a validator with a small `online_delete`.
  `NOT_IN_PUBLIC_RANGE` means the comparison wasn't possible. It is not a failure.

## 1. Confirm (5 minutes)

1. Re-run with a longer delay so load can't be the cause:
   `python3 ledger_history_check.py run --delay 1 --retries 2 --out-dir recheck_$(date -u +%H%M)`
2. Check the node is in a normal state: `server_state` should be `full` or `proposing`, and
   the validated ledger age should be under about 10 s.
   `curl -s -X POST -d '{"method":"server_info"}' http://127.0.0.1:5005 | jq '.result.info | {server_state, complete_ledgers, age: .validated_ledger.age}'`
3. For a **hash mismatch**, compare the same index against a *second* public source
   (another public RPC node or the explorer). If two independent sources agree with each
   other and disagree with you, your node is the outlier. If they disagree with each other,
   the problem is upstream, not on your node.
4. For a **broken link**, fetch both ledgers again (`ledger`, `ledger_index` = seq-1 and seq)
   and compare `parent_hash` with the previous ledger's `ledger_hash` by hand.
5. For a **gap**, run `server_info` again 10 minutes later. If the gap shrinks, the node is
   backfilling. If it doesn't change, it is a persistent hole.

The problem is **confirmed** when it reproduces on the re-run and (for a mismatch) a second
independent source disagrees with your node.

## 2. Preserve evidence (before anything changes)

Nothing in this step writes to the node, the container or its config.

- Keep the run directories (`report.json`, `raw_responses.jsonl`) and record
  `sha256sum` of each file with `date -u`.
- Save `server_info` reduced to non-secret fields (the tool's `report.json` already does
  this: state, build version, complete_ledgers, validated seq/hash).
- Copy the matching window of the node log, read-only, to a host folder. Example:
  `grep -E 'LedgerMaster|InboundLedger|SHAMap|NodeStore' debug.log | tail -n 500 > evidence/log_excerpt.txt`
  Don't write into the container. Read with `docker exec … cat` or the bind-mounted path
  and redirect the output on the host.
- Note disk free space (`df -h`) and the last restart time. Many gaps line up with these two.
- **Never** copy `postfiatd.cfg`, `.env`, validator keys or tokens into the evidence folder.

## 3. Escalate

- **Your node only** (public sources agree with each other): treat it as a local
  database problem. Hand the evidence to whoever owns the host and decide on a maintenance
  window there. Your validator keeps validating only from ledgers it has. A history gap
  alone doesn't stop validation, but a hash mismatch on recent ledgers means your node was
  on a different chain and needs attention now.
- **Public sources disagree** or several validators show the same mismatch: report it to the
  Post Fiat team (Discord validator channel or a GitHub issue on the relevant
  `postfiatorg` repo). Give the ledger indexes, both hashes, the times (UTC) and the SHA-256
  of the raw evidence files. Don't post host IPs, node keys or config.

## 4. Alert thresholds (suggested)

| Condition | Severity |
| --- | --- |
| Exit 1 with a hash mismatch on any of the last 500 ledgers | critical, act now |
| Exit 1 with a broken `parent_hash` link | critical, act now |
| Exit 1 with a gap that persists 2 runs (≥ 10 min apart) and isn't explained by a restart | warning |
| Exit 2 for 3 runs in a row | warning (the check isn't running properly) |
| A single `lgrNotFound` that succeeds on retry | info only |

Run it at most every 15–30 minutes. At the default settings one run makes about 500 light
`ledger` calls spread over about 2 minutes.
