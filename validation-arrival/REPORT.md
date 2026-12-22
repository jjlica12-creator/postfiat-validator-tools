# Validation arrival timing, seen from one validator

Made by `val_arrival.py report` (version 1) from `events.txt.gz`. Every number below can be recomputed with `val_arrival.py check`.

## What was read

| | |
| --- | --- |
| Log file | one postfiatd `debug.log`, 31175821 bytes, SHA-256 `4f00548514fecda91064512a1242ddd28840e90871601562a12a6c0ad4ecd8a7` |
| First and last line | 2026-12-22 03:00:03 UTC to 2026-12-22 05:25:23 UTC (145.3 minutes) |
| Lines read | 130833 |
| Vote lines (`Recording vote with master key`) | 72148 |
| Own validation lines (`CNF Val`) | 2885, of which 2868 come directly after a vote line of one key: that key is this node (`nHDUq..6MJ`) |
| Quorum lines (`Advancing accepted ledger`) | 2886 |
| Vote-like lines that did not match the pattern | 0 |
| Validators seen | 25 (this node and 24 others) |

## How votes were given to rounds

The vote lines carry no ledger number. A round is one vote by this node (2885 in the file). Votes come in bursts, one per ledger, so the file is cut wherever no vote was recorded for 500 ms (3093 bursts). A vote in the same burst as one own vote belongs to that round. A vote outside such a burst (a straggler) goes to the round before it if that round has no vote from this validator yet, otherwise to the round after it on the same condition.

| Other validators' votes | Count |
| --- | --- |
| In the same burst as an own vote | 69034 |
| Straggler, given to the round before | 203 |
| Straggler, given to the round after | 2 |
| Not placed, before the first or after the last own vote (a round cut by the file's edge) | 22 |
| Not placed, between two rounds that both already had this validator's vote | 2 |

- The first and the last round can be cut by the file's edges and are left out: 2883 rounds are in the statistics, 48 votes belong to the two edge rounds.
- Rounds in which every one of the 25 validators has exactly one vote: 2882 of 2883.
- Votes that land in a different round when the silence is set to 400 ms or 600 ms: 2, 1.
- The ledger a round belongs to is read from the `Consensus time for #` line after the own vote, and the quorum line is matched by that ledger number, not by time. The next round is the next ledger in 2883 of 2883 rounds.

## Rounds

| | count | shortest | median | 95th percentile | longest |
| --- | --- | --- | --- | --- | --- |
| Round length: own vote to next own vote (ms) | 2883 | 2998.9 | 3001.7 | 3002.9 | 4004.4 |
| First to last vote of a round (ms) | 2883 | 798.5 | 1156.0 | 1670.2 | 2351.4 |
| Own validation to quorum line (ms) | 2883 | -101.4 | 251.0 | 811.8 | 898.5 |

- Rounds with a quorum line for their ledger: 2883 of 2883 (no ledger number: 0, no quorum line: 0; quorum lines repeated for a ledger: 0).
- The quorum line came before this node's own validation in 2 of 2883 rounds (time below zero).
- Quorum named in those lines: 17 validations: 2883 rounds.
- Votes recorded up to the quorum line, own vote included if it was in by then: 15 votes: 1 rounds, 16 votes: 15 rounds, 17 votes: 2482 rounds, 18 votes: 112 rounds, 19 votes: 133 rounds, 20 votes: 89 rounds, 21 votes: 35 rounds, 22 votes: 13 rounds, 23 votes: 3 rounds.

Own validation to quorum line, by size:

| Time | Rounds | Share |
| --- | --- | --- |
| below 0 ms (quorum line first) | 2 | 0.1% |
| 0 to under 250 ms | 1437 | 49.8% |
| 250 to under 500 ms | 638 | 22.1% |
| 500 to under 750 ms | 466 | 16.2% |
| 750 to under 1000 ms | 340 | 11.8% |
| 1000 to under 1500 ms | 0 | 0.0% |
| 1500 ms or more | 0 | 0.0% |

## Per validator

Sorted by median delay. **Delay** is the time from this node's own validation to the line that records the validator's vote; below zero means the vote was recorded before this node validated. **After first** is the time after the first vote of the round, whoever cast it. **Position** is the order of arrival among all 25 validators (1 = first). **After quorum** counts rounds where the vote was recorded after the quorum line.

| Validator | Votes | Rounds with no vote | Rounds with 2+ votes | Before own validation | Median delay (ms) | 95th pct delay (ms) | Min (ms) | Max (ms) | Median after first (ms) | 95th pct after first (ms) | Median position | Most common position | After quorum |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `nHUwd..ayQ` | 2883 | 0 | 0 | 2019 | -278.2 | 738.1 | -395.3 | 843.2 | 473.4 | 801.4 | 10 | 10 | 442 of 2883 (15.3%) |
| `nHUWc..efX` | 2883 | 0 | 0 | 1617 | -91.5 | 718.9 | -906.5 | 978.1 | 349.2 | 902.9 | 10 | 5 | 413 of 2883 (14.3%) |
| `nHD3s..8dZ` | 2883 | 0 | 0 | 1721 | -89.3 | 615.1 | -974.4 | 716.0 | 363.9 | 765.1 | 8 | 2 | 163 of 2883 (5.7%) |
| `nHBb2..BzM` | 2883 | 0 | 0 | 1567 | -34.5 | 890.3 | -674.8 | 946.1 | 525.2 | 927.5 | 10 | 2 | 611 of 2883 (21.2%) |
| `nHBM2..QWM` | 2883 | 0 | 0 | 1622 | -29.3 | 957.4 | -318.6 | 1067.0 | 734.8 | 1142.3 | 15 | 25 | 1078 of 2883 (37.4%) |
| `nHDUq..6MJ` (this node) | 2883 | 0 | 0 | 0 | 0.0 | 0.0 | 0.0 | 0.0 | 459.7 | 912.7 | 10 | 1 | 2 of 2883 (0.1%) |
| `nHBxx..dvx` | 2883 | 0 | 0 | 1422 | 17.3 | 934.4 | -886.0 | 1038.5 | 484.0 | 964.9 | 12 | 3 | 774 of 2883 (26.8%) |
| `nHBAT..Vvd` | 2883 | 0 | 0 | 1372 | 29.2 | 613.7 | -775.5 | 858.3 | 470.6 | 945.6 | 9 | 4 | 555 of 2883 (19.3%) |
| `nHUhL..w1c` | 2883 | 0 | 0 | 1242 | 53.1 | 863.5 | -927.3 | 955.4 | 538.9 | 903.6 | 10 | 13 | 781 of 2883 (27.1%) |
| `nHUCE..mHj` | 2883 | 0 | 0 | 1280 | 90.1 | 928.9 | -942.5 | 1056.1 | 513.0 | 970.4 | 10 | 3 | 570 of 2883 (19.8%) |
| `nHUUX..5MK` | 2883 | 0 | 0 | 1266 | 90.6 | 1008.8 | -786.6 | 1337.4 | 559.0 | 1031.7 | 12 | 11 | 731 of 2883 (25.4%) |
| `nHUT8..5XE` | 2883 | 0 | 0 | 1155 | 101.7 | 670.7 | -873.7 | 767.8 | 546.8 | 1037.5 | 13 | 16 | 681 of 2883 (23.6%) |
| `nHU74..DSR` | 2883 | 0 | 0 | 835 | 119.0 | 1059.3 | -819.7 | 1229.2 | 669.7 | 1073.7 | 15 | 16 | 833 of 2883 (28.9%) |
| `nHB6Z..QB7` | 2883 | 0 | 0 | 1169 | 135.3 | 889.6 | -940.8 | 1086.3 | 531.4 | 940.9 | 13 | 20 | 997 of 2883 (34.6%) |
| `nHDfS..W1A` | 2883 | 0 | 0 | 737 | 143.0 | 1024.3 | -1678.0 | 1150.1 | 519.1 | 1087.1 | 13 | 9 | 930 of 2883 (32.3%) |
| `nHByM..6Lj` | 2883 | 0 | 0 | 982 | 144.4 | 744.6 | -835.5 | 949.6 | 635.1 | 1016.6 | 12 | 6 | 929 of 2883 (32.2%) |
| `nHUdw..Vd5` | 2883 | 0 | 0 | 876 | 162.1 | 879.3 | -780.7 | 1001.4 | 624.7 | 1067.5 | 14 | 3 | 1004 of 2883 (34.8%) |
| `nHBYK..y4v` | 2883 | 0 | 0 | 904 | 186.9 | 878.0 | -772.4 | 1013.7 | 619.7 | 1108.5 | 14 | 24 | 1141 of 2883 (39.6%) |
| `nHBcn..WNG` | 2883 | 0 | 0 | 1171 | 187.4 | 1020.3 | -840.4 | 1186.3 | 675.1 | 1071.6 | 15 | 22 | 1001 of 2883 (34.7%) |
| `nHBVT..hVS` | 2883 | 0 | 0 | 1107 | 188.1 | 844.0 | -720.5 | 1520.6 | 587.7 | 1141.9 | 13 | 7 | 1036 of 2883 (35.9%) |
| `nHBWF..YCN` | 2883 | 0 | 0 | 44 | 213.4 | 281.0 | -754.4 | 1209.5 | 620.4 | 1152.2 | 16 | 24 | 1280 of 2883 (44.4%) |
| `nHBcL..1rF` | 2883 | 0 | 0 | 308 | 220.0 | 390.7 | -775.8 | 1088.0 | 579.0 | 1067.7 | 16 | 22 | 1252 of 2883 (43.4%) |
| `nHDw5..Tzn` | 2883 | 0 | 0 | 812 | 236.8 | 889.6 | -702.4 | 1228.6 | 686.0 | 1147.5 | 16 | 24 | 1202 of 2883 (41.7%) |
| `nHUzc..9Lr` | 2883 | 0 | 0 | 440 | 380.9 | 959.9 | -659.5 | 1494.1 | 829.3 | 1290.0 | 20 | 25 | 1745 of 2883 (60.5%) |
| `nHUat..a3k` | 2882 | 1 | 0 | 385 | 588.0 | 1381.1 | -882.0 | 2236.0 | 987.2 | 1670.2 | 23 | 25 | 2061 of 2882 (71.5%) |

- Fastest other validator by median delay: `nHUwd..ayQ` at -278.2 ms. Slowest: `nHUat..a3k` at 588.0 ms.
- This node's own vote: median position 10 of 25, median 459.7 ms after the round's first vote, after the quorum line in 2 of 2883 rounds.
- Other validators with a median delay below zero (usually recorded before this node validates): 5 of 24.
- Other validators with at least one round without a vote: 1 of 24. Rounds without a vote, all of them together: 1.
- Other validators whose vote came after the quorum line in more than half of the rounds: 2 of 24.
- Other validators with a 95th-percentile delay of 1,000 ms or more: 5 of 24.

## Limits

- **One vantage point.** The times are what this one node saw. They add the other validator's own speed, the network path between the two and this node's own processing. A validator that is slow here can be fast as seen from somewhere else.
- **Delay is measured from this node's own validation.** It is not the age of the vote. It moves with the moment this node itself validates, which changes from round to round. The "after first" columns do not depend on that moment, but they depend on whoever was first.
- **Votes are given to rounds by time.** The rule is described above. A vote that arrives a whole round late could be counted for the wrong round. The straggler counts, the rounds where everyone voted exactly once and the count for other silence settings show how much room there is for that.
- **One host clock.** All times come from the log's own timestamps, so clock error against real time does not matter, but the times are when the node wrote the line, not when the packet arrived.
- **The log line is specific to postfiatd.** The tool counts a vote whenever the node writes `Recording vote with master key`; it does not check signatures, which ledger the vote was for, or whether the key is on the UNL. A round without a vote means no such line, not proof that the validator was down.
- **One log file.** The result covers only the time span named at the top.

Validator keys are shortened (first characters .. last three). The account named on each vote line is not read. No IP addresses are read or stored.
