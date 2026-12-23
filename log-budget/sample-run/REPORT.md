# Log volume and retention budget

Made by `logbudget.py 1.0` from `debug.log-20261223-060001`.

## Input

| Item | Value |
| --- | --- |
| File | `debug.log-20261223-060001` |
| Size | 112037784 bytes (112.0 MB) |
| Lines | 456411 |
| SHA-256 | `422b432252f1a49c92697e6357425c73d3550d5c423179fd1058baea4b69fed9` |
| First entry | 2026-12-22 21:00:03 UTC |
| Last entry | 2026-12-23 06:00:03 UTC |
| Span | 32400 s (9.00 h) |
| Log entries | 456411 |
| Continuation lines | 0 (0 bytes) |
| Lines before the first entry | 0 (0 bytes) |
| Blank lines | 0 |
| Entries with an unknown severity code | 0 |
| Longest line | 2673 bytes |

Every byte is counted once: the tables below add up to 112037784 bytes and 456411 lines (equal to the file).

## Rate

| Per | Lines | Bytes |
| --- | --- | --- |
| second | 14.1 | 3458 |
| hour | 50712 | 12.4 MB |
| day | 1217096 | 298.8 MB |

## By partition

| Partition | Entries | Lines | Bytes | % of bytes | Bytes per entry |
| --- | --- | --- | --- | --- | --- |
| Validations | 267603 | 267603 | 53231226 | 47.51 | 199 |
| NetworkOPs | 43083 | 43083 | 40992445 | 36.59 | 951 |
| LedgerConsensus | 109841 | 109841 | 12820676 | 11.44 | 117 |
| Protocol | 21715 | 21715 | 2795082 | 2.49 | 129 |
| LedgerMaster | 10704 | 10704 | 1198848 | 1.07 | 112 |
| SQLiteDatabaseImp | 3240 | 3240 | 965301 | 0.86 | 298 |
| ValidatorExclusionManager | 216 | 216 | 33048 | 0.03 | 153 |
| Peer | 8 | 8 | 1075 | 0.00 | 134 |
| LoadMonitor | 1 | 1 | 83 | 0.00 | 83 |

## By severity

| Severity | Entries | Lines | Bytes | % of bytes |
| --- | --- | --- | --- | --- |
| NFO | 456405 | 456405 | 112037132 | 100.00 |
| WRN | 6 | 6 | 652 | 0.00 |

## Top message families

31 families in all; the 25 largest by bytes. Placeholders: `<N>` number, `<HEX>` hex string, `<KEY>` node key, `<ACCT>` account, `<IP>` address, `<URL>` link, `<BASE>` other long base58 text.

| Partition | Sev | Family | Entries | Bytes | % of bytes | Running % |
| --- | --- | --- | --- | --- | --- | --- |
| Validations | NFO | `RCLValidations: Recording vote with master key: <KEY> -> Account: <ACCT>` | 267600 | 53230992 | 47.51 | 47.51 |
| NetworkOPs | NFO | `ConsensusLogger Heartbeat Timer: duration <N>s. mode: proposing. Consensus<Adapt...` | 32379 | 39365437 | 35.14 | 82.65 |
| LedgerConsensus | NFO | `ConsensusLogger onAccept: duration <N>s. startRoundInternal transitioned to Cons...` | 10704 | 3275424 | 2.92 | 85.57 |
| Protocol | NFO | `[<N>] processLedgerRequest: Got request for <N> nodes at depth <N>, return <N> n...` | 21715 | 2795082 | 2.49 | 88.07 |
| LedgerConsensus | NFO | `<N> time votes for <N>` | 22868 | 1886090 | 1.68 | 89.75 |
| NetworkOPs | NFO | `Consensus time for #<N> with LCL <HEX>` | 10704 | 1627008 | 1.45 | 91.20 |
| LedgerConsensus | NFO | `CNF Val <HEX>` | 10704 | 1370112 | 1.22 | 92.42 |
| LedgerMaster | NFO | `Advancing accepted ledger to <N> with >= <N> validations` | 10704 | 1198848 | 1.07 | 93.49 |
| LedgerConsensus | NFO | `Consensus mode change before=proposing, after=proposing` | 10704 | 1188144 | 1.06 | 94.55 |
| LedgerConsensus | NFO | `Entering consensus process, validating, synced=yes` | 10704 | 1134624 | 1.01 | 95.57 |
| LedgerConsensus | NFO | `Our close offset is estimated at <N> (<N>)` | 10704 | 1017752 | 0.91 | 96.48 |
| LedgerConsensus | NFO | `Proposers:<N> nw:<N> thrV:<N> thrC:<N>` | 10972 | 987480 | 0.88 | 97.36 |
| SQLiteDatabaseImp | NFO | `Transaction DB pathname: /var/lib/postfiatd/db/transaction.db; file size: <N> by...` | 3239 | 965222 | 0.86 | 98.22 |
| LedgerConsensus | NFO | `Converge cutoff (<N> participants)` | 10704 | 952656 | 0.85 | 99.07 |
| LedgerConsensus | NFO | `We closed at <N>` | 10704 | 834912 | 0.75 | 99.81 |
| LedgerConsensus | NFO | `No change (NO) on <HEX> : weight <N>, percent <N>, round(s) with this vote: <N>` | 442 | 83741 | 0.07 | 99.89 |
| LedgerConsensus | NFO | `Position change: CTime <N>, tx <N>` | 208 | 32656 | 0.03 | 99.92 |
| LedgerConsensus | NFO | `Position change: CTime <N>, tx <HEX>` | 132 | 20724 | 0.02 | 99.94 |
| LedgerConsensus | NFO | `We have TX consensus but not CT consensus` | 195 | 18915 | 0.02 | 99.95 |
| ValidatorExclusionManager | NFO | `RemoteExclusionListFetcher: Successfully fetched and verified from <URL>` | 108 | 18252 | 0.02 | 99.97 |
| LedgerConsensus | NFO | `No change (YES) on <HEX> : weight <N>, percent <N>, round(s) with this vote: <N>` | 86 | 16426 | 0.01 | 99.98 |
| ValidatorExclusionManager | NFO | `RemoteExclusionListFetcher: All sources accessible, updating exclusions` | 108 | 14796 | 0.01 | 100.00 |
| LedgerConsensus | NFO | `Consensus built old ledger: <N> <= <N>` | 10 | 1020 | 0.00 | 100.00 |
| Peer | NFO | `[<N>] compression enabled false vp reduce-relay base squelch enabled false tx re...` | 2 | 360 | 0.00 | 100.00 |
| Peer | NFO | `[<N>] Public Key: <KEY>` | 2 | 234 | 0.00 | 100.00 |

## By hour

| Hour (UTC) | Entries | Lines | Bytes |
| --- | --- | --- | --- |
| 2026-12-22 21 | 49292 | 49292 | 12242559 |
| 2026-12-22 22 | 54816 | 54816 | 12922701 |
| 2026-12-22 23 | 48919 | 48919 | 12226517 |
| 2026-12-23 00 | 49805 | 49805 | 12288026 |
| 2026-12-23 01 | 50400 | 50400 | 12404962 |
| 2026-12-23 02 | 50051 | 50051 | 12392639 |
| 2026-12-23 03 | 49942 | 49942 | 12411782 |
| 2026-12-23 04 | 49890 | 49890 | 12370586 |
| 2026-12-23 05 | 53248 | 53248 | 12766529 |
| 2026-12-23 06 | 48 | 48 | 11483 |

## Transaction-database free-space line

3239 lines, 0 not in the expected form. Distinct value sets:

| Lines | File size | Page size | Free pages | Free space | pages x size = space | Pages in file | Implied max_page_count | Below 512 MB |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 3239 | 1499136 | 4096 | 4294966928 | 17592184537088 | yes | 366 | 4294967294 | no |

Seconds between consecutive lines (rounded): 10 s x 3237, 11 s x 1.

## Compression measured on the rotated files

| File | On disk (bytes) | Uncompressed (bytes) | Ratio |
| --- | --- | --- | --- |
| `debug.log` | 152813 |  | not compressed |
| `debug.log-20261223-060001` | 112037784 | 112037784 | not compressed |
| `debug.log-20261222-210001.gz` | 7238719 | 112637178 | 0.0643 |
| `debug.log-20261222-120001.gz` | 7248175 | 113006834 | 0.0641 |
| `debug.log-20261222-030001.gz` | 7235042 | 112570639 | 0.0643 |
| `debug.log-20261221-180001.gz` | 7220353 | 112444018 | 0.0642 |

Compressed files together: 28942289 / 450658669 = **0.0642** (15.6 to 1); single files 0.0641 to 0.0643.

## Retention budget

Rate used: 112037784 bytes x 86400 / 32400 s = 298767424 bytes per day (298.8 MB).

| Days kept | Raw | Gzip-compressed |
| --- | --- | --- |
| 2 | 598 MB | 38 MB |
| 7 | 2.09 GB | 134 MB |
| 14 | 4.18 GB | 269 MB |
| 30 | 8.96 GB | 576 MB |

## History kept now

| Item | Value |
| --- | --- |
| Log files listed | 6 |
| Bytes on disk | 141132886 (141.1 MB) |
| Listing taken | 2026-12-23 06:00:50 UTC |
| First entry of the oldest file | 2026-12-21 09:00:03 UTC |
| History available | 45.0 hours |
