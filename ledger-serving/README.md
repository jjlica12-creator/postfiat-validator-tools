# ledger-serving

How much ledger data does a validator hand out to its peers? A postfiatd node answers
`TMGetLedger` requests from peers that are fetching a ledger or a transaction set, and
writes one line per answered request to the `Protocol` partition of `debug.log`:

```
2026-Dec-22 12:00:44.880711551 UTC Protocol:NFO [21143] processLedgerRequest: Got request for 1 nodes at depth 3, return 1 nodes
```

`ledgerserving.py` reads those lines and reports, per local peer id and per hour:
requests, node IDs asked, nodes returned, fill ratio, query depth, requests per second,
failed lookups and each peer's share of the total. Python 3 standard library only.
It reads a log file and writes only the output files you name.

## What the lines mean

Checked against postfiatd `main` (commit `0085a1ff`), `src/xrpld/overlay/detail/PeerImp.cpp`,
function `PeerImp::processLedgerRequest`, and `Tuning.h`. The node in the sample run was
on release 1.0.9; I did not diff that tag against `main`.

| Part of the line | Meaning |
| --- | --- |
| `[21143]` | The node's own connection id for the peer (zero-padded to three digits, so `[027]` is peer 27). It is given out in order of connection, changes when a peer reconnects and means nothing on another node. |
| `Got request for N nodes` | Number of tree node IDs in the request (`nodeids_size`). Requests with more than 12288 IDs are rejected before this function. |
| `at depth D` | How many levels below each asked node to include. Taken from the request if it sets `querydepth` (at most 3); otherwise 2 for a peer with latency of 300 ms or more, else 1. |
| `return M nodes` | Tree nodes put in the reply. One asked ID can return many nodes (the node plus descendants down to depth D), so M is often larger than N. The loop stops taking new IDs at 8192 nodes (soft cap) and a reply never holds more than 12288 (hard cap). |

Other messages of the same function that the tool counts:

| Kind in the output | Log text | Level | What happened |
| --- | --- | --- | --- |
| `exception` | `getNodeFat with nodeId … and ledger info type … throws exception: …` | WRN | A lookup threw, usually `Missing Node`: the node does not hold that tree node. The request carries on with the next ID, and its `Got request` line follows. |
| `returns_false` | `getNodeFat returns false` | WRN | The asked node ID is not in that tree. |
| `no_map` | `Unable to find map` | WRN | No tree to read from; nothing is returned. |
| `invalid_type` | `Invalid ledger info type` | ERR | Should not happen (requests are validated earlier). |
| `send_queue` | `Large send queue` | DBG | The peer already has 192 or more messages queued; request dropped. |
| `too_busy` | `Too busy` | DBG | The node is locally loaded and the peer is not in its cluster; request dropped. |

The last two are only visible if the `Protocol` partition logs at debug level; at the
default info level a refused request leaves no line.

What is **not** in these lines: requests for a ledger header (`liBASE`) return before the
line is written; a request for a ledger or transaction set the node does not have returns
silently; the line does not say whether the request was for the state tree, the transaction
tree or a candidate transaction set, nor how many bytes were sent. So the figures are a count
of answered tree-node requests, not of all ledger traffic.

## Usage

```sh
# on the validator host: copy the lines out of one rotated log (read-only)
docker exec postfiatd grep -E '^[^ ]+ [^ ]+ UTC Protocol:[A-Z]+ \[[0-9]+\] processLedgerRequest: ' \
    /var/log/postfiatd/debug.log-YYYYMMDD-HHMMSS > events.txt

python3 ledgerserving.py parse events.txt --json result.json --peers peers.csv --report REPORT.md
```

The tool also takes a whole `debug.log` (other lines are skipped), a `.gz` file, or `-` for
stdin. `--name` sets the input name printed in the report. Exit code 0 = lines found,
1 = no `processLedgerRequest` line in the input, 2 = usage.

Prefer a rotated file to the live `debug.log`: it no longer changes, so its hash can be
recorded and the run repeated.

Outputs:

- `result.json`: everything (totals, depths, failures, requests-per-second figures, peers, hours).
- `peers.csv`: one row per peer id: `peer, requests, share_requests_pct, asked, returned,
  share_returned_pct, fill_ratio, empty, failed, refused, max_per_second, depth_1, depth_2,
  depth_3, depth_other, first, last, seen_seconds`.
- `REPORT.md`: the same as tables.

Definitions: *fill ratio* = nodes returned / node IDs asked (above 1 when replies include
descendants; below 1 when some asked nodes were missing). *Empty* = a request answered with
0 nodes. *Failed* = `exception` + `returns_false` + `no_map` + `invalid_type` lines.
*Refused* = `send_queue` + `too_busy` lines. *Max per second* = most requests from that peer
inside one clock second. Percentiles are nearest-rank over the seconds that had at least one
request. All times are UTC as printed in the log.

## Sample run

Input: one rotated log of a testnet validator (postfiatd 1.0.9, 25-seat UNL, about 20 peers),
2026-12-22 12:00 to 21:00 UTC. The extract in `sample-run/events.txt.gz` holds only the
`processLedgerRequest` lines (28,766). `sample-run/host-read.txt` has the exact command and
the raw file's size, line count and SHA-256. Full figures: [sample-run/REPORT.md](sample-run/REPORT.md).

| Figure | Value |
| --- | --- |
| Requests answered | 28,763 in 9 h (53.3 per minute on average) |
| Node IDs asked / nodes returned | 34,981 / 374,446 (fill ratio 10.70) |
| Query depth | depth 1: 91.44 %, depth 3: 7.18 %, depth 2: 1.36 %, depth 0: 8 requests |
| Largest reply | 1,252 nodes (6 IDs at depth 2); soft or hard cap never reached |
| Empty replies | 0 |
| Peers that asked | 20; busiest peer 15.2 % of requests, top four 51.9 % |
| Seconds with any request | 3,669 of 32,359 (11.34 %); median 3, 95th percentile 33, busiest second 63 |
| Busiest hour / quietest full hour | 19:00 with 8,198 requests / 15:00 with 1,052 |
| Failed lookups | 3 `Missing Node` exceptions, all for the same state-tree node within 53 ms, from three peers |

What this run showed:

- Serving comes in bursts. Nine seconds in ten have no request; when requests come, several
  peers ask in the same second.
- Sixteen of the 20 peers ask almost only at depth 1, one or two IDs at a time, with some
  single-ID requests at depth 3. Four peers asked mostly at depth 2 or 3. The two busiest of
  those got over 100 nodes per ID asked: 1.4 % and 0.65 % of the requests but 13.4 % and
  7.0 % of all nodes returned. Depth 2 as a whole: 1.36 % of requests, 21.6 % of nodes. The
  share of requests and the share of data served are different things.
- A missing node does not produce an empty reply. Each of the three exceptions was followed by
  a `Got request for 12 nodes at depth 0, return 11 nodes` line for the same peer: the reply
  was one node short.

What normal looked like here, as a starting point (one node, nine hours, not a standard):
tens of requests per minute, replies far below the 8192-node soft cap, no empty replies, and
a handful of failed lookups at most. Worth a look on your own node: replies at the caps,
many `exception` or `returns_false` lines (the node is being asked for history it does not
hold), or one peer id with most of the requests and a high per-second maximum.

## Checks

- `python3 selftest.py`: 176 checks, one line each. Expected values for
  `fixture/fixture.log` were worked out by hand; `fixture/README.md` lists the cases.
- `python3 mutants.py`: 118 deliberate one-place changes to the tool (wrong field, wrong
  boundary, swapped columns, and so on); the self-test fails on every one. The first full run
  had 120 changes and 5 survivors: two changed nothing observable (a `re.match` pattern is
  anchored at the start anyway; `csv` already writes `None` as an empty cell) and were
  removed, the second together with the redundant code it changed; three were real gaps
  (last second when the latest line is not the last in the file, the `depth_3` CSV column,
  the CSV header order) and got new checks.
- `sh reproduce.sh`: runs both of the above, parses `sample-run/events.txt.gz` three times
  with different `PYTHONHASHSEED` values, compares every output byte for byte with
  `sample-run/`, and recounts ten headline figures with a separate `awk` program.
  `sample-run/transcript.txt` is the output of that script on a fresh clone.
- `SHA256SUMS`: hashes of the files in this folder.

## Limits

- One node and one nine-hour file. Other nodes, and the same node while peers are syncing
  from it, will look different.
- Peer ids are connection numbers. A peer that reconnects appears as a new id, so "20 peers"
  means 20 connections that asked, not 20 distinct nodes. The sample extract contains no node
  public keys or addresses, so ids cannot be tied to validators from it.
- Counts answered requests only (see "What is not in these lines"). Refusals under load are
  invisible at info level.
- The log gives node counts, not bytes; state-tree leaves vary in size.
- Lines are grouped by the clock second in the log text; a burst across a second boundary is
  split.

Built by a validator operator with Claude Code (AI-assisted). Read-only; review before use.
