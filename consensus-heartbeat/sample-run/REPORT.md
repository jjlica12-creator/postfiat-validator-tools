# Consensus heartbeat report

## Input

| Item | Value |
| --- | --- |
| File | `heartbeat-lines.log.gz (the 32,379 heartbeat lines of debug.log-20261224-000001)` |
| SHA-256 of the bytes read | `0c7e14b29a9feeeb1efc995b03dfd7ae80752188e0237155b3d99773402dd102` |
| Lines read | 32379 |
| Heartbeat lines decoded | 32379 |
| Heartbeat lines that could not be read (bad time or duration) | 0 |
| Other lines (ignored) | 0 |
| First heartbeat | 2026-12-23T15:00:04.528Z |
| Last heartbeat | 2026-12-24T00:00:02.793Z |
| Decoder | hbdecode.py 1.0 |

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

## The timer itself

| Item | Value |
| --- | --- |
| Gaps between consecutive heartbeats | 32378 |
| Gap in ms: min / median / 95th / max | 998 / 1000 / 1001 / 1040 |
| Gaps of 1500 ms or more (late heartbeats) | 0 |
| Timer ticks missing in those gaps | 0 |
| Lines whose time is earlier than the line before | 0 |
| `duration` field in ms: min / median / 95th / max | 0 / 0 / 1 / 18 |
| Heartbeats with `duration` of 10 ms or more | 1 |
| Longest `duration` | 18 ms at 2026-12-23T23:59:28.769Z |

Five longest gaps:

| Gap (ms) | Ends at |
| --- | --- |
| 1040 | 2026-12-23T21:30:02.083Z |
| 1037 | 2026-12-23T18:23:00.053Z |
| 1026 | 2026-12-23T20:30:01.772Z |
| 1019 | 2026-12-23T23:59:28.769Z |
| 1017 | 2026-12-23T21:15:01.500Z |

## Mode and phase at each heartbeat

| Operating mode | Heartbeats | Share |
| --- | --- | --- |
| proposing | 32379 | 100.00 % |

| Mode change | Count |
| --- | --- |
| none | 0 |

| Phase when the heartbeat started | Heartbeats (about seconds) | Share |
| --- | --- | --- |
| establish | 21663 | 66.90 % |
| open | 10716 | 33.10 % |

| Phase when the heartbeat ended | Heartbeats | Share |
| --- | --- | --- |
| accepted | 10715 | 33.09 % |
| establish | 21664 | 66.91 % |

| `consensus phase` at the end of the line | Heartbeats | Share |
| --- | --- | --- |
| accepted to establish | 36 | 0.11 % |
| establish | 10948 | 33.81 % |
| establish to accepted | 10714 | 33.09 % |
| establish to open | 1 | 0.00 % |
| open to establish | 10680 | 32.98 % |

## Open phase: why the ledger was closed or kept open

| Reason | Meaning | Closed | Kept open |
| --- | --- | --- | --- |
| `why_unexpected` | unexpected timing values (closes at once) | 0 | 0 |
| `why_others_closed` | more than half of the previous proposers have closed or validated | 10716 | 0 |
| `why_no_tx` | no transactions: waits for the idle interval | 0 | 0 |
| `why_under_min_close` | open for less than ledgerMIN_CLOSE | 0 | 0 |
| `why_not_open_long` | open for less than half the previous round | 0 | 0 |
| `why_nothing_against` | nothing against closing | 0 | 0 |
| (none) | no reason clause on the line | 0 | 0 |

| At the heartbeat that closed the ledger | Value |
| --- | --- |
| Open-phase heartbeats | 10716 |
| Ledgers closed | 10716 |
| with transactions in the open ledger | 1970 (18.38 %) |
| `prevProposers`: min / median / 95th / max | 23 / 24 / 24 / 24 |
| `proposersClosed`: min / median / 95th / max | 0 / 9 / 20 / 24 |
| `proposersValidated`: min / median / 95th / max | 19 / 25 / 25 / 25 |
| `openTime` in ms: min / median / 95th / max | 979 / 998 / 999 / 1024 |
| `timeSincePrevClose` in ms: min / median / 95th / max | -3000 / 3000 / 3000 / 5000 |
| `since close` below zero | 2003 |
| previous ledger closed without close-time agreement (`closeAgree: 0`) | 0 |
| peer positions already held: min / median / 95th / max | 0 / 9 / 20 / 24 |

| Idle interval (ms) | Open-phase heartbeats |
| --- | --- |
| 20000 | 10716 |

| `previous ledger close time resolution` as printed (labelled ms; the value is in seconds) | Open-phase heartbeats |
| --- | --- |
| 10 | 10716 |

| Peer transaction sets at the close | Count |
| --- | --- |
| `createDisputes` calls | 98450 |
| new set (`new set? 0`) | 9615 |
| set already compared (`new set? 1`) | 88835 |
| new set identical to ours | 9291 |
| new set different from ours (compared) | 324 |
| disputed transactions found | 354 |
| closes with at least one disputed transaction | 319 |

## Establish phase: what each heartbeat decided

| Outcome | Meaning | Heartbeats | Share |
| --- | --- | --- | --- |
| `cutoff` | consensus reached, round accepted | 10715 | 49.46 % |
| `tx_not_ct` | transactions agreed, close time not yet | 146 | 0.67 % |
| `pause_yes` | paused for lagging validators | 0 | 0.00 % |
| `min_not_reached` | before ledgerMIN_CONSENSUS (first second) | 10716 | 49.47 % |
| `check_too_early` | checkConsensus: not past ledgerMIN_CONSENSUS | 0 | 0.00 % |
| `check_too_fast` | too fast, not enough proposers | 0 | 0.00 % |
| `expired_continue` | time expired, continuing | 0 | 0.00 % |
| `no_consensus` | no consensus yet | 86 | 0.40 % |
| `other` | other | 0 | 0.00 % |

| Pause check | Heartbeats |
| --- | --- |
| `Not pausing (early)` | 10947 |
| `not pausing` | 0 |
| `pausing` | 0 |

| `currentPercentage` on a `no consensus yet` heartbeat | Heartbeats |
| --- | --- |
| 52 | 18 |
| 56 | 25 |
| 60 | 24 |
| 64 | 19 |

## Rounds

| Item | Value |
| --- | --- |
| Rounds accepted (`Converge cutoff`) | 10715 |
| Closed but not accepted before the next close | 0 |
| Accepted with no close seen (start of file) | 0 |
| Closed, not yet accepted at the end of the file | 1 |
| Establish length in ms: min / median / 95th / max | 2000 / 2000 / 2001 / 3010 |
| Establish heartbeats per round: min / median / 95th / max | 2 / 2 / 2 / 3 |
| Rounds with a `no consensus yet` heartbeat | 86 |
| Rounds that waited for close-time agreement | 146 |
| Rounds in which our position changed | 310 |
| Rounds accepted as stalled | 0 |
| Proposers at acceptance: min / median / 95th / max | 23 / 24 / 24 / 24 |
| Agreeing proposers at acceptance: min / median / 95th / max | 16 / 24 / 24 / 24 |
| Rounds accepted with a proposer not agreeing | 509 |
| `currentPercentage` at acceptance: min / median / 95th / max | 68 / 100 / 100 / 100 |
| Rounds with fewer proposers than the round before | 3 |

| Establish length, nearest second | Rounds | Share |
| --- | --- | --- |
| 2 | 10483 | 97.83 % |
| 3 | 232 | 2.17 % |

| `convergePercent_` at acceptance | Rounds | Share |
| --- | --- | --- |
| 40 | 10483 | 97.83 % |
| 60 | 232 | 2.17 % |

| Proposers at acceptance | Rounds | Share |
| --- | --- | --- |
| 23 | 11 | 0.10 % |
| 24 | 10704 | 99.90 % |

| `neededWeight` at acceptance | Rounds | Share |
| --- | --- | --- |
| 50 | 10483 | 97.83 % |
| 65 | 232 | 2.17 % |

## Per hour (UTC)

| Hour | Heartbeats | Open | Establish | Closed | Accepted | No consensus yet | Waiting for close time | Position changes | Late heartbeats | Longest duration (ms) | Establish median (ms) | Establish max (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-23T15:00Z | 3594 | 1190 | 2404 | 1190 | 1189 | 10 | 15 | 39 | 0 | 7 | 2000 | 3001 |
| 2026-12-23T16:00Z | 3598 | 1191 | 2407 | 1191 | 1191 | 4 | 21 | 21 | 0 | 7 | 2000 | 3001 |
| 2026-12-23T17:00Z | 3597 | 1189 | 2408 | 1189 | 1190 | 12 | 17 | 43 | 0 | 7 | 2000 | 3001 |
| 2026-12-23T18:00Z | 3598 | 1189 | 2409 | 1189 | 1189 | 9 | 22 | 34 | 0 | 8 | 2000 | 3001 |
| 2026-12-23T19:00Z | 3598 | 1191 | 2407 | 1191 | 1191 | 7 | 18 | 25 | 0 | 7 | 2000 | 3001 |
| 2026-12-23T20:00Z | 3598 | 1187 | 2411 | 1187 | 1187 | 20 | 17 | 37 | 0 | 7 | 2000 | 3005 |
| 2026-12-23T21:00Z | 3597 | 1195 | 2402 | 1195 | 1194 | 7 | 6 | 35 | 0 | 9 | 2000 | 3001 |
| 2026-12-23T22:00Z | 3598 | 1191 | 2407 | 1191 | 1191 | 10 | 15 | 33 | 0 | 7 | 2000 | 3003 |
| 2026-12-23T23:00Z | 3598 | 1192 | 2406 | 1192 | 1192 | 7 | 15 | 43 | 0 | 18 | 2000 | 3010 |
| 2026-12-24T00:00Z | 3 | 1 | 2 | 1 | 1 | 0 | 0 | 0 | 0 | 1 | 2000 | 2000 |

## Clauses seen

| Clause | Times | Lines |
| --- | --- | --- |
| `disconnected_set` | 0 | 0 |
| `disconnected_still` | 0 | 0 |
| `connected_set` | 0 | 0 |
| `mode` | 32379 | 32379 |
| `net_phase` | 32379 | 32379 |
| `timer_entry` | 32379 | 32379 |
| `accepted_idle` | 0 | 0 |
| `net_time` | 32379 | 32379 |
| `phase` | 32379 | 32379 |
| `check_ledger` | 32379 | 32379 |
| `net_ledger` | 32379 | 32379 |
| `view_changed` | 0 | 0 |
| `state_on_change` | 0 | 0 |
| `prev_mismatch` | 0 | 0 |
| `handle_wrong` | 0 | 0 |
| `bow_out` | 0 | 0 |
| `prev_equal` | 0 | 0 |
| `have_ledger` | 0 | 0 |
| `still_wrong` | 0 | 0 |
| `start_round` | 0 | 0 |
| `peer_proposals` | 0 | 0 |
| `consider_close` | 0 | 0 |
| `changed_phase` | 0 | 0 |
| `finishing` | 32379 | 32379 |
| `phase_open` | 10716 | 10716 |
| `since_close` | 10716 | 10716 |
| `idle_interval` | 10716 | 10716 |
| `close_params` | 10716 | 10716 |
| `why_unexpected` | 0 | 0 |
| `why_others_closed` | 10716 | 10716 |
| `why_no_tx` | 0 | 0 |
| `why_under_min_close` | 0 | 0 |
| `why_not_open_long` | 0 | 0 |
| `why_nothing_against` | 0 | 0 |
| `closing` | 10716 | 10716 |
| `close_ledger` | 10716 | 10716 |
| `dispute_set` | 98450 | 9342 |
| `dispute_same` | 9291 | 9291 |
| `dispute_compare` | 324 | 319 |
| `dispute_count` | 324 | 319 |
| `phase_establish` | 21663 | 21663 |
| `converge` | 21663 | 21663 |
| `min_not_reached` | 10716 | 10716 |
| `update_positions` | 10947 | 10947 |
| `needed_weight` | 10947 | 10947 |
| `proposers` | 10947 | 10947 |
| `no_close_time` | 148 | 148 |
| `position_change` | 310 | 310 |
| `pause_check` | 10947 | 10947 |
| `pause_early` | 10947 | 10947 |
| `pause_yes` | 0 | 0 |
| `pause_no` | 0 | 0 |
| `tx_stalled` | 0 | 0 |
| `stalled_detected` | 0 | 0 |
| `expired_continue` | 0 | 0 |
| `expired` | 0 | 0 |
| `unable` | 0 | 0 |
| `have_consensus` | 10861 | 10861 |
| `tx_not_ct` | 146 | 146 |
| `cutoff` | 10715 | 10715 |
| `check` | 10947 | 10947 |
| `check_too_fast` | 0 | 0 |
| `check_too_early` | 0 | 0 |
| `reached_params` | 11033 | 10947 |
| `alone_reached` | 0 | 0 |
| `alone_not_reached` | 0 | 0 |
| `stalled` | 0 | 0 |
| `adjusted` | 10947 | 10947 |
| `percentage` | 11033 | 10947 |
| `check_reached` | 10861 | 10861 |
| `moved_on` | 0 | 0 |
| `too_long` | 0 | 0 |
| `no_consensus` | 172 | 86 |

## Text the decoder did not recognise

| Item | Value |
| --- | --- |
| Pieces | 0 |
| Lines with at least one | 0 |
