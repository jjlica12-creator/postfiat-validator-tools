# Disputed transactions in consensus

Made by `txdisputes.py 1.0` from `events.txt.gz`. NOTE.md explains the three kinds of lines counted here.

## Input

| Item | Value |
| --- | --- |
| Source file | `debug.log-20261223-150002` (rotated, not compressed), postfiatd 1.0.9, testnet |
| Source file size | 113400655 bytes, 465491 lines |
| Source file SHA-256 | `f6bcd28934f26b3dbabd310080fe0b743e888923465d112f2f354da71b8bf7ea` |
| Extract read by the tool | `sample-run/events.txt.gz`, 54924 lines, SHA-256 of the unpacked text `6a1cae3f3db2e2307787afc27bfb88ec48b6db8a53dfc4851271b96f244ced91` |
| File read by the tool | `events.txt.gz` |
| Lines read | 54924 |
| First entry | 2026-12-23 06:00:05.462 UTC |
| Last entry | 2026-12-23 15:00:03.532 UTC |
| Span | 32398 s |
| Lines not in the log format | 0 |
| Lines of other partitions | 0 |
| Known partitions, message not used | 0 |
| LedgerConsensus lines above info level | 0 |
| Consensus lines before the first round start | 3 |

## Lines counted

| Line | Count |
| --- | --- |
| `Consensus time for #N with LCL ...` (round start) | 10721 |
| `No change (NO) on ...` | 464 |
| `No change (YES) on ...` | 84 |
| `Proposers:...` (one per pass) | 10938 |
| `Position change: CTime ..., tx ...` | 406 |
| `We have TX consensus but not CT consensus` | 133 |
| `Converge cutoff (N participants)` | 10720 |
| `CNF Val ...` | 10720 |
| `Consensus built old ledger: A <= B` | 14 |
| `Advancing accepted ledger to N ...` | 10721 |

## Rounds

A round runs from its `Consensus time for #N` line to its `Converge cutoff` line. A round with no `Converge cutoff` line in the file is incomplete and is left out of everything below.

| Item | Value |
| --- | --- |
| Rounds started | 10721 |
| Complete rounds | 10720 |
| Incomplete rounds (left out) | 1 |
| Rounds with at least one disputed transaction | 459 (4.28 %) |
| Rounds with a position change | 406 |
| Rounds with a close-time split (`not CT consensus`) | 133 |
| Rounds with `Consensus built old ledger` | 14 |
| Rounds whose ledger has an `Advancing accepted ledger` line | 10720 |
| Rounds with dispute lines but no `Proposers` line after them | 0 |

Passes per round (one `Proposers` line is one pass of the position update):

| Passes | Rounds | Of them disputed |
| --- | --- | --- |
| 1 | 10502 | 395 |
| 2 | 218 | 64 |

## Disputed transactions

One row of `disputes.csv` is one transaction in one round.

| Item | Value |
| --- | --- |
| Disputed transactions (round and transaction pairs) | 514 |
| Distinct transaction ids | 514 |
| Ids disputed in more than one round | 0 |
| Our first vote NO (we did not have it in our set) | 430 (83.66 %) |
| Our first vote YES (we had it, some peer did not) | 84 (16.34 %) |
| With one `No change` line only | 480 |
| With more than one line | 34 |
| Most lines for one transaction in one round | 2 |
| First line in a pass after the first | 3 |
| Still with a line in the round's last pass | 478 |
| Both YES and NO lines seen in one round | 0 |
| Counter not 1, 2, 3 ... as the source implies | 0 |
| Disputed rounds with a position change | 11 |
| Disputed rounds where two different transaction sets were proposed | 0 |
| Disputed rounds with `Consensus built old ledger` | 0 |

Disputed transactions per disputed round:

| Transactions | Rounds |
| --- | --- |
| 1 | 409 |
| 2 | 47 |
| 3 | 1 |
| 4 | 2 |

Our vote and the weight on the first line of each disputed transaction (weight = share of yes votes in percent, ours included, rounded down):

| First vote | Weight | Transactions |
| --- | --- | --- |
| NO | 4 | 166 |
| NO | 8 | 38 |
| NO | 12 | 38 |
| NO | 16 | 26 |
| NO | 20 | 33 |
| NO | 24 | 28 |
| NO | 28 | 20 |
| NO | 32 | 20 |
| NO | 36 | 17 |
| NO | 40 | 14 |
| NO | 44 | 21 |
| NO | 48 | 9 |
| YES | 88 | 11 |
| YES | 92 | 19 |
| YES | 96 | 54 |

## Round time, disputed against undisputed

Time from the round start line to the `Converge cutoff` line. A round counts as slow from 3500 ms. Close-time splits also lengthen a round, so the rows are split by that as well. Median and 90th percentile are nearest-rank values.

| Rounds | Count | Mean ms | Median ms | 90th pct ms | Max ms | Slow | Slow share |
| --- | --- | --- | --- | --- | --- | --- | --- |
| All complete | 10720 | 3020.4 | 3000.1 | 3000.6 | 4003.7 | 218 | 2.03 % |
| Undisputed | 10261 | 3015.0 | 3000.0 | 3000.6 | 4002.2 | 154 | 1.50 % |
| Disputed | 459 | 3139.8 | 3000.3 | 4000.5 | 4003.7 | 64 | 13.94 % |
| Undisputed, close time agreed | 10133 | 3002.6 | 3000.0 | 3000.5 | 4001.3 | 26 | 0.26 % |
| Undisputed, close-time split | 128 | 4000.6 | 4000.6 | 4001.1 | 4002.2 | 128 | 100.00 % |
| Disputed, close time agreed | 454 | 3130.3 | 3000.3 | 4000.4 | 4003.7 | 59 | 13.00 % |
| Disputed, close-time split | 5 | 4000.6 | 4000.7 | 4000.8 | 4000.8 | 5 | 100.00 % |

## By hour

| Hour (UTC) | Rounds | Disputed rounds | Disputed tx | NO lines | YES lines | Position changes | Close-time split rounds | Built old | Mean ms disputed | Mean ms undisputed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-23 06 | 1191 | 40 | 49 | 46 | 4 | 34 | 16 | 0 | 3100.2 | 3015.7 |
| 2026-12-23 07 | 1190 | 60 | 66 | 58 | 10 | 53 | 13 | 9 | 3150.3 | 3015.0 |
| 2026-12-23 08 | 1192 | 50 | 55 | 54 | 5 | 36 | 12 | 0 | 3120.6 | 3013.2 |
| 2026-12-23 09 | 1193 | 67 | 76 | 77 | 11 | 25 | 8 | 1 | 3194.2 | 3007.2 |
| 2026-12-23 10 | 1191 | 60 | 70 | 53 | 22 | 47 | 12 | 0 | 3167.0 | 3013.3 |
| 2026-12-23 11 | 1192 | 53 | 59 | 54 | 9 | 48 | 15 | 0 | 3094.7 | 3015.0 |
| 2026-12-23 12 | 1187 | 43 | 46 | 37 | 12 | 57 | 24 | 0 | 3116.7 | 3025.3 |
| 2026-12-23 13 | 1192 | 38 | 38 | 37 | 3 | 58 | 15 | 4 | 3184.5 | 3014.8 |
| 2026-12-23 14 | 1191 | 48 | 55 | 48 | 8 | 48 | 18 | 0 | 3104.4 | 3015.8 |
| 2026-12-23 15 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | n/a | 3000.8 |

## What this report cannot say

- Whether a disputed transaction ended up in the ledger of that round. The log does not say; look the id up on the ledger.
- When our vote changed. The node writes that at debug level only. Two different transaction sets in one round's `Position change` lines show that our set changed.
- Which validator disagreed. No node key or address is in these lines.
- A dispute where nobody disagrees with us any more writes no line, so "no further line" means the peers we hear came over to our side, or we changed.

## Host command and what it printed

```
The rotated log file was read on the validator host with the script below, sent
over ssh from the operator's machine (ssh validator-host 'bash -s' < host-read.sh).
It streams the file once out of the container, hashes and counts the bytes on the
way, and keeps only the consensus lines the tool uses. Nothing is written on the host.

--- host-read.sh
F=/var/log/postfiatd/debug.log-20261223-150002
echo "host_read_start=$(date -u '+%Y-%m-%d %H:%M:%S UTC')" >&2
sudo docker exec postfiatd ls -l --time-style=long-iso $F >&2
sudo docker exec postfiatd nice -n 10 cat $F | tee >(sha256sum | sed 's/-$/(the bytes sent)/' >&2) >(wc -lc >&2) | grep -E '^[^ ]+ [^ ]+ UTC (LedgerConsensus:NFO (No change|Position change|Proposers:|Converge cutoff|We have TX consensus|CNF Val|Consensus built old ledger)|LedgerConsensus:(WRN|ERR|FTL) |NetworkOPs:NFO Consensus time for|LedgerMaster:NFO Advancing accepted)' | nice -n 10 gzip -1
sleep 1
echo "host_read_end=$(date -u '+%Y-%m-%d %H:%M:%S UTC')" >&2

--- what it printed on stderr
host_read_start=2026-12-23 16:26:05 UTC
-rw-r--r-- 1 root root 113400655 2026-12-23 15:00 /var/log/postfiatd/debug.log-20261223-150002
 465491 113400655
f6bcd28934f26b3dbabd310080fe0b743e888923465d112f2f354da71b8bf7ea  (the bytes sent)
host_read_end=2026-12-23 16:26:08 UTC

--- the file was read twice, not once
A first run of the same script, 20 seconds earlier, had the wrong partition name
for the 'Consensus built old ledger' line (LedgerMaster instead of LedgerConsensus),
so its extract lacked those 14 lines. Its stderr, for the same bytes:
host_read_start=2026-12-23 16:25:45 UTC
-rw-r--r-- 1 root root 113400655 2026-12-23 15:00 /var/log/postfiatd/debug.log-20261223-150002
 465491 113400655
f6bcd28934f26b3dbabd310080fe0b743e888923465d112f2f354da71b8bf7ea  (the bytes sent)
host_read_end=2026-12-23 16:25:48 UTC
The first extract equals the second one minus the 14 lines (checked with diff).
sample-run/events.txt.gz is the second extract.
```

## Second count with awk

```
rounds_started 10721
rounds_complete 10720
rounds_incomplete 1
disputed_rounds 459
disputed_tx_rows 514
distinct_tx 514
first_vote_no 430
first_vote_yes 84
nochange_no_lines 464
nochange_yes_lines 84
position_change_lines 406
rounds_with_position_change 406
disputed_rounds_with_position_change 11
not_ct_lines 133
rounds_not_ct 133
old_ledger_lines 14
rounds_built_old 14
rounds_with_two_or_more_passes 218
slow_rounds_disputed 64
slow_rounds_undisputed 154
```

## Test results

```
selftest.py: 286 passed, 0 failed
mutants.py: 212 mutants: 212 caught, 0 survived, 0 not applied

Every check prints one line in sample-run/selftest.txt, every change one line in
sample-run/mutants.txt. The fixture is fixture/fixture.log (120 lines, 15 rounds,
described line by line in fixture/README.md).

History of the mutation run, as it happened:
- The self-test passed at once with 269 checks. The first mutation run then had 215
  changes: 196 caught, 17 survived, 2 not applied (typing errors in the list).
- Of the 17 survivors, 3 changed nothing the tool can show and were taken out
  (search instead of match on two patterns that start with ^; a guard for zero voters
  that was dead code and was removed from the tool).
- The other 14 were real gaps in the self-test. 17 checks were added for them:
  day 0, text after the round-start hash, a cutoff followed by a later Proposers line,
  dispute lines pending when the next round starts, weight rounded down and not to
  nearest, NO cannot reach weight 100, only the word YES counts as our yes vote, rows
  in order of first appearance, voters taken from the pass of the first line, the yes
  count using the first vote, counter maximum not being the last counter, an old-ledger
  line in an undisputed round, weights sorted by vote first, table rows in order.
- Final run: the two lines at the top.
```
