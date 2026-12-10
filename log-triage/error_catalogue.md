# postfiatd log error catalogue and alert thresholds

Tool: `validator_log_triage.py` (read-only, Python 3 stdlib only).
Data: one Post Fiat testnet validator, postfiatd 1.0.9 in Docker, all retained debug logs
(2026-12-07 03:00 → 2026-12-09 01:28 UTC, about 46 h, 6 files, 2,445,213 lines).
Work done by Claude Code under the operator's direction. Read-only: no restarts, no config
changes, no secrets; IPs, node keys, accounts and hashes are redacted in all output.

## 1. What was found (observed, from the run transcript)

| Category | FTL | ERR | WRN | Busiest hour (ERR+WRN) |
| --- | --- | --- | --- | --- |
| peer | 0 | 2 | 5 | 4 (Dec 9 00:00) |
| consensus | 0 | 0 | 1 | 1 (Dec 7 08:00) |
| ledger | 0 | 11 | 8 | 10 (Dec 9 00:00) |
| overlay | 0 | 0 | 4 | 2 (Dec 9 00:00) |
| other | 0 | 0 | 0 | 0 |
| **total** | **0** | **13** | **18** | 16 (Dec 9 00:00) |

Cross-check: an independent `zcat -f debug.log* | grep -cE ":(ERR|WRN|FTL) "` gives 31, the
same as the script's `kept=31`. Per-partition grep counts reconcile with the categories:
ledger 19 = NodeFamily:ERR 11 + Protocol:WRN (processLedgerRequest) 5 + SQLiteDatabaseImp:WRN 3;
overlay 4 = the other Protocol:WRN lines (9 − 5); peer 7 = Peer:WRN 5 + PeerFinder:ERR 2;
consensus 1 = Validations:WRN 1.

Most lines (22 of 31) fall in one 46-minute burst, Dec 9 00:42–01:28 UTC. The logs show a
peer (overlay id `[5551]`) completing its handshake at 00:45:26, sending a 357-manifest batch
at 00:45:30, and asking us for ledger state nodes at 00:46:01. Those requests are the same
second as the first `NodeFamily:ERR Missing node` lines. Our node stayed `proposing` with 21
peers; `state_accounting` shows `full.transitions=1` (unchanged since the Dec 3 boot), and the
container's StartedAt/RestartCount were identical before and after the run.

## 2. Catalogue: recurring messages, what they mean, what to do

"Seen" = count in the 46 h of retained logs. "Meaning" marks what is observed here and what is
interpretation.

| Rule id | Example (redacted) | Seen | Meaning | Operator action |
| --- | --- | --- | --- | --- |
| LEDGER-MISSING-NODE | `NodeFamily:ERR Missing node in <HASH>` / `in <seq>` | 11 | Our node store did not have a ledger state-tree node that was looked up. **Observed:** every occurrence is the same second as a peer's `processLedgerRequest` (00:46:01 peer [5551]; 01:24:21–23 peers [002], [011]). Two looked-up seqs (8740708, 8740710) are below our `complete_ledgers` lower bound read at 01:26 and 01:28 (8741165); two (8741275, 8741612) are inside it, and the logs don't say why those nodes were missing. **Interpretation:** peers asking for history we don't keep (online-delete keeps only ~970 ledgers here); not a fault in our own consensus. | None while bursty and the server stays `proposing`/`full`. Investigate if ≥50/h, or together with our own state leaving `full`, `InboundLedger` errors, or gaps in `complete_ledgers`: check disk health and free space, then consider a resync (operator decision). |
| LEDGER-REQ-MISSING-NODE | `Protocol:WRN [<peer#>] processLedgerRequest: getNodeFat … Missing Node: State Tree: hash <HASH>` | 5 | The peer-facing side of the line above: we could not serve one requested node. **Observed:** the next line says `Got request for 11 nodes at depth 0, return 10 nodes`, so the peer got a partial answer. | None. Same escalation as LEDGER-MISSING-NODE. |
| OVERLAY-MANIFEST-BATCH | `Protocol:WRN [<peer#>] Large manifest batch: 357 from <IP> <NODEKEY>` | 4 | A peer sent its whole list of validator manifests at once (356–357, the size of the testnet's manifest set). **Observed:** right after a new peer's handshake (00:45:26 → 00:45:30). Normal when a node connects or restarts. | None. Alert only if many per hour (could be a misbehaving or spamming peer). |
| PEER-STREAM-TRUNC | `Peer:WRN [<peer#>] onReadMessage from <NODEKEY> at <IP>: stream truncated` | 3 | A peer closed the TLS connection without a clean shutdown. Normal peer churn. | None unless the peer count drops (health report checks peers). |
| PEERFINDER-CONNECT-TEST | `PeerFinder:ERR Logic testing <IP> with error, Connection timed out` | 2 | PeerFinder checks whether a peer that advertises an inbound port is reachable; a timeout means **that peer's** port is closed or firewalled. **Observed:** both tested ports were the ports of peers that had just connected and sent manifest batches. It is about the other node, not ours. | None. (Logged as ERR, which is why naive "any ERR" alerts fire on it.) |
| PEER-PING-TIMEOUT | `Peer:WRN [<peer#>] <IP> failed: Ping Timeout` | 2 | A peer stopped answering pings and was dropped. | None unless sustained (≥30/h) or the peer count falls. |
| LEDGER-SQLITE-SLOW | `SQLiteDatabaseImp:WRN checkoutDb took 12 ms` | 3 | Getting a SQLite connection took longer than the node's internal warning limit; 12–19 ms here. | None at this size. If values reach hundreds of ms or repeat every hour, check disk I/O (`iostat -x 5`) and disk space. |
| CONSENSUS-SLOW-LEDGER-LOOKUP | `Validations:WRN getLedgerByHash took 12 ms` | 1 | A ledger lookup during validation handling was slow; **observed** in the same second as two SQLite warnings (Dec 7 08:26:00), so one brief I/O blip. | None if isolated. Repeated slow lookups + missed validations → disk I/O check. |
| (any) FTL | — | 0 | Fatal: the node is about to abort. | Always page the operator. |
| UNCLASSIFIED (`other`) | — | 0 | A message no rule knows. | Read it, decide, then add a rule to the rules file. |

## 3. Recommended alert thresholds (built into the script; override with `--rules`)

Per clock hour, counting ERR+WRN lines per category:

| Category | WARN at | CRIT at | Why |
| --- | --- | --- | --- |
| peer | 30/h | 100/h | Busiest hour here was 4; peer churn is normal. |
| consensus | 3/h | 10/h | Only 1 line in 46 h; consensus trouble should alert fast. |
| ledger | 50/h | 200/h | Busiest hour was 10, all from peers' history requests. A lower limit would page on normal peer behaviour. |
| overlay | 30/h | 100/h | Busiest hour was 2. |
| other | 1/h (any ERR) | 10/h | Unknown messages need a human look once. |
| FTL | any → CRIT | | |

Back-test on all retained logs (`--hours 48`): **0 alerts, OVERALL OK**. Lowering the ledger
WARN to 5/h in a rules file (`strict.json`) makes the same data return WARN for Dec 9 00:00
(10/h) and 01:00 (6/h), exit 1, which shows the threshold path works.

Limitation: only ~46 h of logs exist (logrotate every 9 h, 4 compressed files kept), so these
are first-cut limits. Re-check them after a week of daily runs (`--json-out` keeps the history).

### Note for the existing health report
The host's `postfiat-health-report` "recent errors" check WARNs on **any** non-peer ERR in the
last hour. On Dec 9 01:23 UTC it showed WARN (`ERR=8 (+2 peer-connection)`) and at 01:29
`ERR=11 (+2 peer-connection)`: the 8 are the 00:46:01 NodeFamily lines and the 11 add the three
from 01:24 — all LEDGER-MISSING-NODE lines from peers' history requests (raw lines in raw_lines.txt). Recommendation: treat
`NodeFamily:ERR Missing node` like peer timeouts there (count it, WARN only at ≥50/h).

## 4. How other validators use it

```
sudo python3 validator_log_triage.py                      # last 24 h, default log path
sudo python3 validator_log_triage.py --hours 48 --json-out triage.json
PF_TRIAGE_LOGS='/var/log/postfiatd/debug.log*' sudo -E python3 validator_log_triage.py
python3 validator_log_triage.py --dump-defaults > rules.json   # edit rules/thresholds
sudo python3 validator_log_triage.py --rules rules.json
```
Exit codes: 0 OK, 1 WARN, 2 CRIT, 3 no logs. Settings: log glob (plain and `.gz`), lookback
hours, rules/thresholds JSON, number of templates shown, optional JSON output.
