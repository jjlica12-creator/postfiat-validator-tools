# Reading the consensus heartbeat line of `debug.log`

For operators of a postfiatd validator. Source references are to tag `v1.0.9` of
`postfiatorg/postfiatd`; every one is listed in [`refs.tsv`](refs.tsv) and can be
re-checked with `sh check-refs.sh`. Short names used below:

| Short | File |
| --- | --- |
| NetworkOPs | `src/xrpld/app/misc/NetworkOPs.cpp` |
| RCLConsensus | `src/xrpld/app/consensus/RCLConsensus.cpp` |
| Consensus.h | `src/xrpld/consensus/Consensus.h` |
| Consensus.cpp | `src/xrpld/consensus/Consensus.cpp` |
| Parms | `src/xrpld/consensus/ConsensusParms.h` |
| DisputedTx | `src/xrpld/consensus/DisputedTx.h` |

"Live" below means the sample run in [`sample-run/REPORT.md`](sample-run/REPORT.md):
one validator, nine hours (2026-12-23 15:00 to 2026-12-24 00:00 UTC), 32,379
heartbeat lines, a 25-seat UNL. "Not seen live" means the text is known only from
the source and from the test fixture. The repository's `docs/consensus.md`
describes the algorithm; it does not mention this log line.

## What the line is

Once a second (`ledgerGRANULARITY` = 1 s, Parms 102; timer set at NetworkOPs 997)
the node runs `processHeartbeatTimer` (NetworkOPs 1036). Everything consensus
does inside that call is appended to one text buffer and written as a single
line when the call ends:

```
<time> UTC NetworkOPs:NFO ConsensusLogger Heartbeat Timer: duration 0.000s. mode: proposing. Consensus<Adaptor>::timerEntry. ... consensus phase establish.
```

- The line is collected only if the node is validating or the log level is info
  or lower (RCLConsensus 1134), and it is then written whatever the level
  (RCLConsensus 1153). A validator therefore always has it. Live it is about
  1.2 kB a line and about 35 % of the bytes of `debug.log`.
- `duration D.DDDs` is the time the heartbeat call itself took, cut to
  milliseconds (RCLConsensus 1150). Live: 0 ms in the median, 1 ms at the 95th
  percentile, 18 ms at most.
- The time at the start of the line is when the line was written, so the
  difference between two lines is the real spacing of the timer. Live: 998 to
  1040 ms, never a missing second.

**Watch:** a gap of 1.5 s or more means at least one heartbeat did not run on
time (the job queue or the host was busy); a `duration` of hundreds of
milliseconds means the consensus step itself was slow. Either one delays this
node's proposals and validations.

## Before consensus runs: peers and mode

| Text | Meaning | Source |
| --- | --- | --- |
| `set mode to DISCONNECTED: Node count (N) has fallen below required minimum (M).` | Fewer peers than the minimum. The line ends here: consensus is not run on this heartbeat. | NetworkOPs 1050, 1059, 1072 |
| `already DISCONNECTED. too few peers (N), need at least M` | Still too few peers; again nothing else on the line. | NetworkOPs 1064 |
| `setting mode to CONNECTED based on N peers.` | Enough peers again. | NetworkOPs 1082 |
| `mode: X.` or `mode: X, changing to Y.` | The operating mode when the heartbeat started. | NetworkOPs 1089, 1098 |

**Watch:** on a validator the mode should be `proposing` on every line (live:
32,379 of 32,379). Any other word, or either DISCONNECTED text, means the node
was not taking part. None of the first three texts was seen live.

## Start of the consensus step

| Text | Meaning | Source |
| --- | --- | --- |
| `Consensus<Adaptor>::timerEntry.` | The consensus step begins. | Consensus.h 864 |
| `Nothing to do during accepted phase.` | The previous round is accepted and the next ledger is still being built; the step ends. | Consensus.h 866, 868 |
| `Set network adjusted time to T.` | The network time used for this step (whole seconds). | Consensus.h 873 |
| `Phase open.` / `Phase establish.` | The phase when the step started. | Consensus.h 877 |
| `checkLedger. network ledgerid A,  previous ledger B.` | A is the ledger most trusted validators build on, B the one this node builds on. They should be equal. | Consensus.h 1121, 1125 |

If A and B differ the line continues with `View of consensus changed during ...`
(also logged as a warning) and `State on consensus change ...`, both followed by
JSON, then `handleWrongLedger.`, `Bowing out of consensus.` if the node was
proposing, and either `Have the consensus ledger ...` with a restart of the round
(`startRoundInternal transitioned to ConsensusPhase::open ...`,
`number of peer proposals,previous proposers: N,M.`, and when more than half of
the previous proposers have already proposed, `consider closing the ledger
immediately.` followed by a second `Consensus<Adaptor>::timerEntry.` inside the
same line) or `Still on wrong ledger.` (Consensus.h 1128 to 1143, 1067, 1822,
1106, 707, 731 to 737, 1112). `Changed phase to << X.` follows when that changed
the phase (Consensus.h 881).

**Watch:** any of the wrong-ledger texts means this node had left the network's
chain for a moment. Not seen live in nine hours.

Live, a heartbeat never started in the accepted phase: the next round had always
begun before the next second. Phases at the start of a heartbeat were 10,716 open
(33.10 %) and 21,663 establish (66.90 %): one second open, two seconds
establishing, 3.02 s a ledger.

## Open phase: when to close the ledger

`phaseOpen.` (Consensus.h 1171) is followed by three clauses of numbers and then
the decision.

1. `calculating how long since last ledger's close time based on mode : M,
   previous closeAgree: 0|1, previous close time: T1, previous parent close time
   + 1s: T2, previous close time seen internally: T3, last close time: T4, since
   close: N.` (Consensus.h 1201 to 1210). `last close time` is the agreed close
   time of the previous ledger if the round agreed on one, otherwise the time
   this node saw (Consensus.h 1191). `since close` is in milliseconds and can be
   negative, because an agreed close time is rounded to the close time
   resolution and can lie ahead of the clock. Live: negative at 2,003 of 10,716
   closes (18.69 %), between -3000 and 5000 ms, which is consistent with a 10 s
   resolution. It is not an error.
2. `idle interval set to Nms based on ledgerIDLE_INTERVAL: 15000, previous ledger
   close time resolution: Rms.` The idle interval is the larger of 15 s and twice
   the resolution (Consensus.h 1213 to 1216; Parms 83). **The unit printed after
   R is wrong:** the value is the resolution's count in seconds
   (`closeTimeResolution()` returns `NetClock::duration`, whose period is one
   second: RCLCxLedger.h 81 to 82, `include/xrpl/basics/chrono.h` 67), printed
   with the letters "ms" (Consensus.h 1221). Live the line says `10ms` and the
   idle interval is 20000 ms, that is 2 x 10 s.
3. `shouldCloseLedger params anyTransactions: 0|1, prevProposers: N,
   proposersClosed: N, proposersValidated: N, prevRoundTime: Nms,
   timeSincePrevClose: Nms, openTime: Nms, idleInterval: Nms, ledgerMIN_CLOSE:
   2000ms.` (Consensus.cpp 41). `anyTransactions` says whether the open ledger
   holds a transaction (RCLConsensus 277). `proposersClosed` is the number of
   peers that have already sent a proposal for this round.
   `proposersValidated` is the number of trusted validations received for the
   previous ledger (Consensus.h 1177; RCLConsensus 283). `openTime` is how long
   this ledger has been open.

The decision is the first rule that applies (Consensus.cpp 52 to 101):

| Order | Text on the line | Rule | Closes? |
| --- | --- | --- | --- |
| 1 | `closing ledger: shouldCloseLedger Trans=... Prop: a/b Secs: s (last: p).` | previous round shorter than -1 s or longer than 10 min, or more than 10 min since the last close (Consensus.cpp 52, 63); also a warning line | yes |
| 2 | `closing ledger because enough others have already.` | `proposersClosed + proposersValidated` is more than half of `prevProposers` (Consensus.cpp 67, 71) | yes |
| 3 | `no transactions, returning.` | no transactions: close only when `timeSincePrevClose` has reached the idle interval (Consensus.cpp 78, 79) | only then |
| 4 | `not closing because under ledgerMIN_CLOSE.` | open for less than 2 s (Consensus.cpp 83, 86; Parms 99) | no |
| 5 | `not closing because not open long enough.` | open for less than half the previous round (Consensus.cpp 93, 96) | no |
| 6 | `no reason to not close.` | none of the above (Consensus.cpp 101) | yes |

When the ledger closes the line continues with `closing ledger.` (Consensus.h
1237) and `closeLedger transitioned to ConsensusPhase::establish, mode: M, number
of peer positions: N.` (Consensus.h 1455), then one `createDisputes: new set? X.`
for each peer position whose transaction set this node already holds.
**`new set? 0` means the set is new and `new set? 1` means it was compared
before** (the code prints the negation of "was inserted", Consensus.h 1837). A new
set is followed by `both sets are identical.` or by `comparing existing with new
set: OURS,THEIRS. disputes: N.` (Consensus.h 1844, 1848, 1894).

Live, all 10,716 closes were by rule 2, on the first heartbeat of the open phase
(`openTime` 979 to 1024 ms). `proposersValidated` was never below 19 while half of
`prevProposers` is 12, so rule 2 was met by the validations of the previous ledger
alone, even at the 0 peers that had proposed in some rounds. The idle interval
(rule 3) and the two minimum-open rules (4 and 5) were never reached: on this
network a validator in step with the others closes as soon as its first heartbeat
after the previous ledger arrives, with or without transactions (1,970 closes,
18.38 %, had a transaction). At the close the node already held 0 to 24 peer
positions (median 9); 324 of 9,615 new peer sets differed from its own, with 354
disputed transactions in 319 closes.

**Watch:** rule 1 (never expected); `proposersValidated` falling toward half of
`prevProposers` (validations are arriving late); rule 3 with a close only after
20 s (this node no longer sees the others close); `prevProposers` falling.

## Establish phase: reaching agreement

`phaseEstablish.` (Consensus.h 1370) is followed by `convergePercent_ P is based
on round duration so far: Rms, previous round duration: Qms, avMIN_CONSENSUS_TIME:
5000ms.` P is R x 100 divided by the larger of Q and 5 s (Consensus.h 1383 to
1385; Parms 127). With rounds of 2 to 3 s the divisor is always the 5 s floor, so
P is simply 20 for every second of the round: 20, 40, 60.

On the first heartbeat R is about 1000 ms, below `ledgerMIN_CONSENSUS` (1950 ms),
and the step ends with `ledgerMIN_CONSENSUS not reached: 1950ms.` (Consensus.h
1394, 1396; Parms 87). Live: 10,716 heartbeats, one for every round.

From the second heartbeat on:

| Text | Meaning | Source |
| --- | --- | --- |
| `updateOurPositions. peerCutoff T, ourCutoff T.` | Peer proposals older than 20 s are dropped; our own is refreshed after 12 s. | Consensus.h 1504; Parms 69, 72 |
| `neededWeight N.` | Share of votes a close time needs so that we switch to it: 50 below P = 50, 65 from 50, 70 from 85, 95 from 200. | Consensus.h 1583; Parms 149 to 156 |
| `Proposers:N nw:W thrV:V thrC:C` | N peers proposing; V votes needed to move our close time; C votes (75 %) needed for close time agreement. No full stop or space follows. | Consensus.h 1597, 1600; Parms 160 |
| `No close time consensus.` | No close time has C votes yet. | Consensus.h 1639 |
| `Position change: CTime S, tx H` | Our proposal changed (close time or transaction set). No full stop follows. | Consensus.h 1658 |
| `shouldPause? Not pausing (early).` | No pause: we are not ahead of the validated ledger, or nobody is lagging, or we are not validating, or the round is already longer than 15 s. | Consensus.h 1247, 1270, 1275 |
| `shouldPause? not pausing.` / `shouldPause? pausing  consensuslog (working seq: ..., laggards: ..., quorum: ...).` | The node is ahead and some validators lag: it continues, or waits for them (also a warning). | Consensus.h 1355, 1360 |
| `checkConsensus: prop=a/b agree=c validated=d time=e/f proposing? 1 minimum duration ... 1950ms max consensus time 15000ms minimum consensus percentage: 67.` | a peers proposing now, b at the end of the previous round, c with our transaction set, d that have already moved to a later ledger, e ms into this round, f ms the previous round took. | Consensus.cpp 190 |
| `Not reached.` | e is not above 1950 ms. | Consensus.cpp 202, 204 |
| `Too fast, not enough proposers. Not reached.` | fewer than three quarters of the previous proposers, and the round is still shorter than the previous one plus 1950 ms. | Consensus.cpp 208, 215 |
| `checkConsensusReached params: agreeing: c, total: a, count_self: 1, minConsensusPct: 67, reachedMax: 0.` | The test that follows. `reachedMax` is 1 after 15 s. | Consensus.cpp 115; Parms 79, 96 |
| `agreeing and total adjusted: c+1,a+1.` | We count ourselves when proposing. | Consensus.cpp 157 |
| `currentPercentage: N, consensus reached.` / `..., consensus not reached.` | N is (c+1) x 100 / (a+1), cut to a whole number; 67 or more is enough. | Consensus.cpp 161, 163 |
| `reached.` / `reached, but stalled.` | Agreement on the transaction set. No space follows. | Consensus.cpp 233 |
| second `checkConsensusReached ...` then `We see no consensus, but enough nodes have moved on` | Asked again with d in place of c: 67 % of the proposers already work on a later ledger. | Consensus.cpp 249 |
| `Consensus taken too long.` | The round is longer than the limit (10 times the previous round, at least 15 s, at most 120 s). | Consensus.cpp 261 |
| `No consensus.` (twice) | Not yet; try again next second. | Consensus.cpp 268; Consensus.h 1762 |
| `Consensus has been reached.` | The transaction set is agreed. | Consensus.h 1803 |
| `We have TX consensus but not CT consensus.` | Transactions agreed, close time not: wait another second. | Consensus.h 1410 |
| `Converge cutoff (N participants). Transitioned to ConsensusPhase::accepted.` | The round is over. N and the round's length become `prevProposers` and `prevRoundTime` of the next round. | Consensus.h 1416, 1419, 1420 |

Texts for rare cases, none seen live: `Consensus not reached and nobody shares our
position.` and `Consensus reached because nobody shares our position and maximum
duration has passed.` (no peer positions at all; Consensus.cpp 134, 138);
`Transaction H is stalled. ...` (DisputedTx 139), `Consensus detects as stalled
with a/b proposers, and N stalled disputed transactions.` (Consensus.h 1739) and
`consensus stalled.` (Consensus.cpp 149); `Consensus time has expired in round N;
continue until round M. {...}.`, `Consensus expired. {...}.` and `Unable to reach
consensus {...}.` (Consensus.h 1781, 1788, 1799), each followed by JSON.

Live, 10,715 rounds were accepted:

- 10,483 (97.83 %) on the second heartbeat, at 2000 ms, `convergePercent_` 40,
  `neededWeight` 50.
- 232 (2.17 %) needed a third heartbeat (about 3000 ms, 60, 65): 86 because
  fewer than 67 % agreed at two seconds (`currentPercentage` 52 to 64 on the `No
  consensus.` heartbeat) and 146 because the transactions were agreed but the
  close time was not.
- No round needed a fourth. The longest establish phase was 3010 ms.
- 24 peers were proposing in 10,704 rounds and 23 in 11. At acceptance at least
  one peer still had a different transaction set in 509 rounds (4.75 %); the
  lowest `currentPercentage` at acceptance was 68 (16 of 24 peers agreeing).
- Our own position changed in 310 rounds. The pause check answered `Not pausing
  (early)` every time.

**Watch:** rounds that need a fourth heartbeat or more; `prop=a/b` with a below
b for many rounds (peers dropping out); `pausing`; `Consensus taken too long`,
`expired`, `Unable to reach consensus`, `stalled` (all also logged as warnings or
errors); a rising share of `No consensus.` or of `We have TX consensus but not CT
consensus.` heartbeats (live: 0.40 % and 0.67 % of establish heartbeats).

## End of the line

`timerEntry finishing in phase X.` (Consensus.h 888) is the phase after the step.
The last clause, `consensus phase X.` or `consensus phase X changed to Y.`
(NetworkOPs 1105 to 1111), compares the phase with the one NetworkOPs saw at the
end of the previous heartbeat, so it can differ from the clause before it:

- `accepted changed to establish` (live: 36 times): the open phase began and the
  ledger was closed within one heartbeat, so NetworkOPs never saw `open`.
- `establish changed to open` (live: once): the step ended in `accepted`, and the
  next round had already started when NetworkOPs looked.

Neither is a fault.

## A healthy validator in one paragraph

One line a second, `duration` near zero, `mode: proposing`, equal ledger ids in
`checkLedger`; one `Phase open` heartbeat that closes with "enough others have
already"; one `Phase establish` heartbeat that stops at `ledgerMIN_CONSENSUS not
reached`; one that ends in `Converge cutoff`. A few rounds in a hundred take one
second more. Anything else is worth a look, and `hbdecode.py` counts it.

## Limits

- Read from one node over nine hours on the Post Fiat testnet, postfiatd 1.0.9.
  The rare texts are taken from the source, not observed.
- The line is this node's view. `prop`, `agree` and `proposersValidated` count
  what had reached this node when the heartbeat ran.
- The explanation of negative `since close` values is my reading of the code and
  fits the values seen; I did not trace individual ledgers to prove it.
- `ConsensusLogger onAccept` lines (written when a round is accepted, partition
  `LedgerConsensus`) are a different line and are not covered here.
