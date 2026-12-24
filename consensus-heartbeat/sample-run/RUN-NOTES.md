### Where the input came from

| Item | Value |
| --- | --- |
| Node | one Post Fiat testnet validator, postfiatd 1.0.9 in Docker, default info log level |
| Log file read | `/var/log/postfiatd/debug.log-20261224-000001` inside the container (rotated at 2026-12-24 00:00:03 UTC) |
| Size and lines of that file | 113,711,838 bytes, 469,218 lines |
| SHA-256 of that file | `9b5d767ef8e769ffd5a2bb73758b6f02a26a5c0af462901e8cc5c9b26712b2fa` |
| First and last line of that file | 2026-Dec-23 15:00:03.824923778 and 2026-Dec-24 00:00:03.283662176 UTC |
| Read | once, 2026-12-24 05:30:21 to 05:30:35 UTC, with [`host-read.sh`](host-read.sh) (`docker exec ... cat` through a pipe; nothing written on the host); its output is [`host-read.txt`](host-read.txt) |
| Lines kept | the 32,379 lines containing ` NetworkOPs:NFO ConsensusLogger Heartbeat Timer: ` (no other line of the file names the timer) |
| Kept lines, uncompressed | 39,368,764 bytes, SHA-256 `2b19a904e3e65716617a0f66aeb1576d8bebb3551c89165dc3cba9901be48929` |
| Kept lines as published | `heartbeat-lines.log.gz` (`gzip -9 -n`), the file hashed in the table above |

The kept lines hold times, ledger hashes, transaction-set hashes and counters;
no address, key or host name. An earlier run of another tool (`exclusion-fetch`)
read the same rotated file once earlier the same day (between 01:26 and 01:41 UTC), for other lines.

### What is from the live log and what only from the fixture

Seen in this log: 38 of the 73 clauses of the catalogue (the table "Clauses
seen" shows which), one ledger-close reason (`why_others_closed`), three
establish outcomes (`cutoff`, `tx_not_ct`, `no_consensus`) plus the first-second
`min_not_reached`, one operating mode (`proposing`), no late heartbeat, no
unrecognised text. Covered only by `fixture/`: the other 35 clauses (disconnected
and mode-change lines, wrong-ledger handling, the five other close reasons,
pausing, stalled, expired, moved-on and nobody-shares-our-position texts, the
accepted-phase heartbeat), late and backwards heartbeats, rounds abandoned or
without a close, and unrecognised text.

### Second count

`awk -f second-opinion.awk` on the same lines gives [`awk-counts.txt`](awk-counts.txt).
All 45 values agree with this report; the comparison is in the README.
