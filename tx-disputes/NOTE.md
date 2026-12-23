# Disputed transactions in consensus: what the log lines mean

For operators of a postfiatd node. Source references are to
[postfiatorg/postfiatd](https://github.com/postfiatorg/postfiatd) at tag `v1.0.9`
(commit `32723c15e686a2088f2c83017a6ff909d93822cd`); file paths are under `src/xrpld/`.
Line numbers are those of that tag.

## Background in four sentences

Every few seconds each validator proposes the set of transactions it wants in the next
ledger. When a peer's set differs from ours, each transaction that is in one set and not
in the other becomes a *dispute* (`consensus/Consensus.h` 1828-1894, `createDisputes`).
About once a second the node goes over its disputes and decides, for each, whether to keep
or change its own yes/no vote (`Consensus.h` 1492-1562, `updateOurPositions`, calling
`DisputedTx::updateVote`, `consensus/DisputedTx.h` 277-338). The round ends when enough
proposers propose the same set and the close time is agreed (`Consensus.h` 1400-1416).

## Line 1: `No change (YES|NO) on <tx> : weight W, percent P, round(s) with this vote: C`

Written by `DisputedTx::updateVote` (`DisputedTx.h` 324-327), journal `LedgerConsensus`,
info level, once per dispute per pass, **only when our vote stays the same and somebody
disagrees with us**.

| Part | Meaning | Source |
| --- | --- | --- |
| `YES` / `NO` | Our vote. YES: the transaction is in our proposed set. NO: it is not (we had not seen it in time, or we had dropped it). | `DisputedTx.h` 324 |
| `<tx>` | The transaction id (public ledger data). | 325 |
| `weight W` | Share of yes votes in percent, ours included, rounded down: `(yays*100 + (100 if we vote yes)) / (nays + yays + 1)`. Only peers whose proposed set we hold have a vote. `-1` when the node is not proposing. | 307-318 |
| `percent P` | How far into the round we are: time spent in the establish phase as a percentage of the previous round's time, with a floor of 5 seconds for the latter. | `Consensus.h` 1383-1384, `ConsensusParms.h` 126-127 |
| `C` | Passes in a row in which this vote was kept. Starts again at 1 after a change. | `DisputedTx.h` 321-323, 332 |

When the line is **not** written:

- We vote YES and no peer votes no, or we vote NO and no peer votes yes: nothing to decide (`DisputedTx.h` 284-288).
- Our vote changes: that is logged at debug level only (`We now vote ...`, 332-335).

The vote changes when `weight` is on the other side of a threshold that rises during the
round: more than 50 % yes is needed at first, 65 % once `percent` reaches 50, 70 % from 85,
95 % from 200, and each step needs at least two passes
(`ConsensusParms.h` 146-165, `getNeededWeight` from line 172). So a NO with weight 48 stays NO; a
NO with weight 52 at the start turns into YES on that pass.

## Line 2: `Position change: CTime T, tx <set>`

Written by `Consensus::updateOurPositions` (`Consensus.h` 1643-1660) when the node sends a
new proposal. `<set>` is the id of our whole transaction set, not a transaction. There are
three causes, and the line does not say which:

1. a dispute vote changed, so our set changed (1537-1562);
2. the close time we vote for changed (1643-1644);
3. our last proposal was older than 12 seconds (`proposeINTERVAL`, 1645, `ConsensusParms.h` 72).

Two `Position change` lines with different `<set>` values in one round prove cause 1. One
line alone does not: in the sample run 406 rounds had a position change and only 11 of
them had a dispute line at all.

Note that `nw` on the `Proposers:N nw:.. thrV:.. thrC:..` line (`Consensus.h` 1599-1603) is
the needed weight for the **close time** vote. A dispute has its own counter and can still
be at 50 when that line already says 65.

## Line 3: `Consensus built old ledger: A <= B`

Written by `LedgerMaster::consensusBuilt` (`app/ledger/detail/LedgerMaster.cpp`
1106-1126) under the journal name `LedgerConsensus` (it is not in the `LedgerMaster`
partition, which is easy to get wrong when filtering). `A` is the ledger our round just
built, `B` the newest ledger the node already holds as validated. The line means the
network had validated that ledger before our own round finished building it; the node
then skips the acceptance check for it. It is a sign of being a moment late, not of a
fork: the ledger we built still has to match, and a mismatch is reported by other lines.

## What an operator can conclude

- **A few disputes an hour are normal.** They show transactions reaching validators at
  slightly different times. In the sample run 4.28 % of rounds had one, and 84 % of the
  disputed transactions were ones we voted NO on at first because a minority of peers had
  them and we did not (weight 4 to 48).
- **`NO` with a low weight** (4 = one of 25): a few peers proposed a transaction most of
  the network, including us, had not included yet. It normally goes into the next ledger.
- **`YES` with a high weight** (96 = 24 of 25): we and nearly everyone had it; one peer did
  not.
- **Disputes can cost a second.** With the close time agreed, a disputed round took a
  fourth second in 13.0 % of cases in the sample, an undisputed one in 0.26 %.
- **Many lines for the same transaction in one round**, `C` climbing to 4 or more, or
  `percent` beyond 100, mean the validators are not converging. Look then for
  `Consensus detects as stalled` (error level, `Consensus.h` 1736-1745) and for slow
  rounds. None of that occurred in the sample.

## What an operator should not conclude

- Not that a transaction failed or was rejected. The lines say nothing about whether it
  entered the ledger; look the id up.
- Not that our node "lost" or misbehaved when it voted NO. Voting NO on a transaction we
  did not have is what the protocol asks for.
- Not who disagreed. No node key appears in these lines at info level.
- Not that the absence of lines means absence of disputes: a dispute where everybody we
  hear agrees with us is silent, and so is the pass on which we change our vote.
- Not that `Position change` means a transaction dispute. Most are close-time changes.
- Not that `Consensus built old ledger` is a fault by itself. Count it; act only if it
  comes with missed validations or a falling agreement score.

## Counting these lines

`txdisputes.py` in this folder does it for one log file; `sample-run/REPORT.md` is one
nine-hour run. A plain count without the tool:

```sh
grep -c ' LedgerConsensus:NFO No change (' debug.log
grep -c ' LedgerConsensus:NFO Consensus built old ledger' debug.log
```

The heartbeat line of the `NetworkOPs` partition can repeat text of other messages, so
match on the partition as above, not on the bare words.
