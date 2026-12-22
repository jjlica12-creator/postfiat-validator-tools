# close-time-votes

A validator's `debug.log` is full of lines like `16 time votes for 851256081`,
`8 time votes for 851256082` and, now and then, `We have TX consensus but not CT consensus`.
`ctvotes.py` turns those lines into numbers: how often the votes are split, how large the
biggest group is, whether your own node closes with the majority, and what a close-time
disagreement costs per ledger. One pass over the file, read-only, Python standard library
only, no RPC call and no network.

[`sample-run/REPORT.md`](sample-run/REPORT.md) is a run on a postfiatd 1.0.9 testnet validator:
the log file it rotated at 12:00 UTC on 2026-12-22 (03:00:03 to 12:00:02 UTC, 10,715 rounds,
ledgers 9115056 to 9125770, 24 proposing peers).

## What the sample run showed

- **A split vote is the normal case, not a fault.** The votes named one single second in only
  226 rounds (2.11 %). They named two seconds in 8,958 rounds (83.6 %) and three in 1,531
  (14.29 %). The earliest and latest vote were never more than 2 s apart.
- The most-named second had a median of 84 % of the votes (10th percentile 76 %, lowest 52 %).
  It never fell under half and two seconds never tied.
- This node closed on the most-named second in 9,785 rounds (91.32 %). In 930 rounds (8.68 %)
  it was in the minority: 310 times one second early, 620 times one second late. In 74 rounds
  no peer named its second.
- The logged close offset was 0 in 9,785 rounds, -1 in 620 and +1 in 310, the mirror of the
  line above.
- `We have TX consensus but not CT consensus` appeared in **148 rounds (1.38 %)**, never more
  than once per round. Those rounds took one more one-second pass: a median of 4,002 ms from
  one `Converge cutoff` to the next against 3,001 ms for the others (mean 4,001.9 against
  3,009.1).
- The line appeared only in rounds whose votes fall on two different rounded close times
  (resolution 10 s): 148 of 1,316 such rounds, and 0 of the 9,399 rounds whose votes round to
  one time.
- No ledger was closed without close-time agreement: `previous closeAgree` was 1 after all
  10,715 rounds.
- 231 rounds needed a second voting pass (`nw:65`); 148 of them had the close-time line, the
  others were waiting for the transaction set. 252 rounds had a `Position change` line and 436
  a disputed-transaction line.

These are one node's measurements over nine hours of one day. See "Limits" before applying
them to another validator.

## What the lines mean

Read from the public postfiatd source (`postfiatorg/postfiatd`, branch `main` at commit
`0085a1f`, read on 2026-12-22; the node that wrote the sample log runs release 1.0.9, which
may differ from `main`):

| log line | where | meaning |
|---|---|---|
| `We closed at T` | `src/xrpld/app/consensus/RCLConsensus.cpp`, `doAccept` | the second, on the network clock, at which this node closed its open ledger (raw, not rounded) |
| `N time votes for T` | same place | N peers' proposals carried T as their raw close time |
| `Our close offset is estimated at X (C)` | same place; `medianCloseOffset` in `src/xrpld/consensus/ConsensusTypes.h` | lower weighted median of all C close times (peers plus own) minus the own one; fed to the node's close-time adjustment |
| `Proposers:P nw:W thrV:V thrC:C` | `src/xrpld/consensus/Consensus.h`, `updateOurPositions` | one pass of the vote on *rounded* close times with P peer positions: a time needs V votes to become this node's position and C (`avCT_CONSENSUS_PCT` of the participants; 19 of 25 in the sample) to count as agreed |
| `We have TX consensus but not CT consensus` | `Consensus.h`, `phaseEstablish` | the transaction set is agreed, no rounded close time has C votes yet; the round waits for the next timer pass |
| `Converge cutoff (P participants)` | same place | the round is accepted |
| `previous closeAgree: 0/1` (heartbeat line) | `Consensus.h`, `phaseOpen` | whether the ledger before was closed with an agreed close time |

Rounding is `roundCloseTime` in `src/xrpld/consensus/LedgerTiming.h`: to the nearest multiple
of the resolution, half up. With a 10 s resolution, votes for ...14 and ...15 round to
different times; that is the only situation in which the sample shows a disagreement. In the
sample the pass line was `Proposers:24 nw:50 thrV:12 thrC:19` in 10,711 passes,
`Proposers:24 nw:65 thrV:16 thrC:19` in 231 and `Proposers:23 nw:50 thrV:12 thrC:18` in 5.

## Use it on your own validator

```sh
# 1. one filtered copy of a log file (rotated or live; it is only read). Keys and addresses
#    are replaced in case a line carries one. DOCKER="sudo docker" if needed.
docker exec postfiatd grep -E '^[^ ]+ [^ ]+ UTC (LedgerConsensus|NetworkOPs|LedgerMaster):' \
    /var/log/postfiatd/debug.log \
  | sed -E 's/n[1-9A-HJ-NP-Za-km-z]{40,}/NKEY/g; s/[0-9]{1,3}(\.[0-9]{1,3}){3}(:[0-9]+)?/IPADDR/g' \
  | gzip -9 -n > events.txt.gz

# 2. anywhere (not on the validator)
python3 ctvotes.py parse events.txt.gz --json result.json --rounds rounds.csv.gz --report REPORT.md
```

The log must be at `info` level for these partitions (the default `debug.log` of a postfiatd
container is). `parse` also accepts a plain-text file.

Outputs:

- `REPORT.md`: the tables.
- `result.json`: the same figures as data.
- `rounds.csv.gz`: one row per round with these columns: `ledger`, `accept_utc`, `round_ms`,
  `accept_to_accept_ms`, `proposers`, `establish_steps`, `nw_last`, `ct_no_consensus`,
  `position_changes`, `disputes_no`, `disputes_yes`, `we_closed`, `peer_votes` (`time:votes`
  pairs), `total_votes`, `distinct_times`, `spread_s`, `plurality_time`, `plurality_votes`,
  `tie`, `own_votes`, `own_with_plurality`, `own_minus_plurality_s`, `rounded_distinct`,
  `offset`, `offset_count`, `offset_median_calc`, `offset_mean_calc`, `close_agree`,
  `resolution_s`, `validated_after_accept_ms`, `built_old`, `truncated`.

How a round is cut out of the log: every `Consensus time for #N` line ends the round that
built ledger N-1 and starts the next. The record before the first such line started before
the file and is left out of every figure (`truncated`); a round not finished at the end of
the file is dropped and counted. The ledger number is checked two ways (the hash in `CNF Val`
against the next round's `LCL`, and `seq:` in the `onAccept` line); the report shows the count
of differences.

## Check it yourself

```sh
python3 selftest.py     # 119 checks, one line each, on a hand-built fixture
sh reproduce.sh         # re-derives the sample run and compares
```

- [`fixture/events.txt`](fixture/events.txt) has one round per parsing branch: unanimous,
  split with the own vote in the majority, own vote in the minority with a disagreement and
  disputes, own vote alone with a negative offset, a tie, a round without a vote block after a
  gap in the ledger numbers, a truncated first record, an unfinished last round, unknown
  lines, and heartbeat lines that quote other messages. The expected values in `selftest.py`
  were worked out by hand; the working is in the comments.
- `reproduce.sh` parses `sample-run/events.txt.gz` three times with different
  `PYTHONHASHSEED` values into a temporary folder, compares `result.json`, `rounds.csv.gz` and
  `REPORT.md` byte for byte with the published ones, then counts seven of the main figures a
  second way with awk and compares them with `result.json`.
  [`sample-run/transcript.txt`](sample-run/transcript.txt) is its output.
- The self-test was also run against 27 copies of `ctvotes.py` with one deliberate error each
  (wrong median, no rounding, wrong ledger number, swapped YES and NO, and so on). 26 made at
  least one check fail. The one that did not (dropping `^` from a pattern used with
  `re.match`) does not change what the code does.

## Files

| file | what |
|---|---|
| `ctvotes.py` | the parser and report generator |
| `selftest.py`, `fixture/events.txt` | self-test and its hand-built input |
| `reproduce.sh` | re-derive and compare the sample run |
| `sample-run/events.txt.gz` | the input of the sample run: the 163,350 LedgerConsensus, NetworkOPs and LedgerMaster lines of the node's log file, as filtered on the host |
| `sample-run/result.json`, `rounds.csv.gz`, `REPORT.md` | outputs of the sample run |
| `sample-run/selftest.txt`, `transcript.txt` | output of `selftest.py` and `reproduce.sh` |
| `SHA256SUMS` | SHA-256 of every file above |

## How the sample run was made

- The validator was not queried, restarted or changed. One command on the host at
  2026-12-22 16:26:14 UTC read the rotated log file once (the `grep | sed` of step 1 above,
  through `docker exec`, with `ls`, `sha256sum` and `wc` of the file) and nothing was written
  there. The file had 465,097 lines; 163,350 passed the filter. The `sed` replaced nothing:
  these lines carry no node keys or addresses.
- Everything else ran on another machine from that one copy: the parser was written and tried
  against it, then run once more for the published outputs.
- The work was done by Claude Code (an AI coding agent) under the direction of the
  validator's operator.

## Limits

- One node's view of one network on one day. Which second a peer "votes" for depends on when
  its proposal was built and on this node's clock adjustment; another node will count
  differently.
- "Votes" here are raw close times from the peers' proposals plus the node's own, as logged
  when the round is accepted. The vote that decides a ledger's close time is taken on rounded
  times during the round and is logged only at debug level; the report infers it from the
  rounding rule and the `not CT consensus` line.
- Durations are differences of log timestamps. The consensus timer runs once a second, so
  round lengths come out in steps of one second.
- The offset rule cannot be told from this data: the median rule of `main` and the older
  rounded-mean rule give the same value in all 10,715 rounds. The self-test has cases where
  they differ.
- A round is recognised only if the node was taking part (`Consensus time for` lines). Time
  spent out of sync is not measured.
- Line meanings come from reading `main`, not the 1.0.9 release tag.
