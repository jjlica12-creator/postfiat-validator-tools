# Fixture

`fixture.log` is a made-up log of 120 lines, written by hand for the self-test. Ids are
one hex digit repeated 60 times plus a four-digit number, so they are easy to tell apart;
ledger hashes start with `1C1`, transaction-set ids with `5E7`. Nothing in it comes from a
real node.

| Lines | Round | What it is there for |
| --- | --- | --- |
| 1-13 | none | Before the first round: a line that is not a log line, five impossible dates (unknown month, day 32, hour 24, minute 60, second 60), a `Peer` line and a `NetworkOPs` heartbeat line that both contain the text of a dispute line, a round start at warning level, two `LedgerMaster` lines that must be ignored, a consensus line and a warning with no round open. |
| 14-18 | 100 | Undisputed, one pass, 3000.1 ms. |
| 19-24 | 101 | One transaction, our vote NO, weight 4, one line. |
| 25-33 | 102 | Two transactions: NO with two lines (weight 48 then 44, counter 1 then 2), YES with one line in the first pass only. Two passes, 4000 ms. |
| 34-40 | 103 | A YES line that first appears in the second pass. 3999.5 ms. |
| 41-51 | 104 | Our vote changes: NO in pass 1, nothing in pass 2, YES (counter 1 again) in pass 3. Two `Position change` lines with different sets. 5000 ms. |
| 52-59 | 105 | Counter jumps from 1 to 3. |
| 60-64 | 106 | A dispute line with weight -1 and no `Proposers` line before the cutoff. |
| 65-73 | 107 | Undisputed, close-time split, two `Position change` lines with the same set and different close times. |
| 74-84 | 108 | YES twice, close-time split, `Consensus built old ledger`. Its accepted line comes before the round ends. |
| 85-90 | 109 | A dispute line after the cutoff, then a second cutoff line with another participant count. No accepted line for this ledger. |
| 91-95 | 110 | The transaction of round 101 again, with 23 proposers (weight 8 of 24 voters = 2 yes votes). |
| 96-103 | 111 | A dispute line, then a `Position change` before any `Proposers` line, then a second transaction with 199 proposers (weight 0 of 200 voters = 0 or 1 yes votes). |
| 104-108 | 112 | One-digit fractions, CR LF line ends, starts at 10:59:59.5 and ends in the next hour. |
| 109-117 | 113 | Starts on 31 December and ends on 1 January. An error-level line, and two lines that are almost dispute lines (lower-case id, 63-character id). |
| 118-120 | 114 | Starts and never reaches a cutoff: left out of the figures. |

The expected values in `selftest.py` were written from this table and from the lines
themselves, not from the tool's output.

`second-opinion.awk` is meant for real logs. On this fixture it differs from the tool on
purpose-built oddities: it accepts the two almost-dispute lines of round 113, and it
counts only passes that have a `Proposers` line (rounds 106, 109 and 111 have one without).
