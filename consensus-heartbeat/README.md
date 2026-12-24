# consensus-heartbeat

Explains and decodes the line a postfiatd node writes to `debug.log` once a second:

```
<time> UTC NetworkOPs:NFO ConsensusLogger Heartbeat Timer: duration 0.000s. mode: proposing. Consensus<Adaptor>::timerEntry. ...
```

It is about a third of the log by bytes and holds, second by second, what consensus
did: the phase, why the open ledger was closed, how many validators proposed and
agreed, and when the round was accepted.

| File | What it is |
| --- | --- |
| [`NOTE.md`](NOTE.md) | Operator note, written by hand: every clause of the line in plain language with the source file and line at `v1.0.9` that writes it, what to watch and what a bad value looks like. |
| [`refs.tsv`](refs.tsv), [`check-refs.sh`](check-refs.sh) | The 129 source references of the note as data, and a script that checks each against the tagged source. |
| [`hbdecode.py`](hbdecode.py) | Decoder, Python 3 standard library. Reads a `debug.log` (or only its heartbeat lines, plain or `.gz`) once and writes a report, one CSV row per round and one per hour. Text it does not know is counted and shown, never dropped. |
| [`second-opinion.awk`](second-opinion.awk) | Counts the main figures a second way, sharing no code with the decoder. |
| [`selftest.py`](selftest.py), [`fixture/`](fixture/) | 165 checks with expected values worked out by hand from hand-made lines. |
| [`mutants.py`](mutants.py) | 228 deliberate faults in the decoder; each must make the self-test fail. |
| [`reproduce.sh`](reproduce.sh) | Re-derives everything in `sample-run/` from the published input and compares byte for byte. |
| [`sample-run/`](sample-run/) | One real nine-hour run: input, report, CSV files and all outputs. |

## Use

```sh
python3 hbdecode.py /path/to/debug.log --report REPORT.md --rounds rounds.csv --hours hours.csv
docker exec postfiatd cat /var/log/postfiatd/debug.log | python3 hbdecode.py - --report REPORT.md
```

Reading is all it does. On a validator, read the log through a pipe as in the second
line, or copy it first; a nine-hour file (32,379 heartbeat lines) takes about six
seconds of one core.

## The sample run

[`sample-run/REPORT.md`](sample-run/REPORT.md): one validator on the Post Fiat testnet
(postfiatd 1.0.9, 25-seat UNL), 2026-12-23 15:00 to 2026-12-24 00:00 UTC.

| Finding | Figure |
| --- | --- |
| Heartbeats | 32,379 in nine hours; spacing 998 to 1040 ms; none late; `duration` 18 ms at most |
| Rhythm | one second open, two establishing: 10,716 ledgers closed, 3.02 s each |
| Why the ledger closed | always "enough others have already", on the first heartbeat of the open phase; `proposersValidated` (19 to 25) alone was above half of `prevProposers` (12) every time |
| Rounds accepted | 10,715: 10,483 (97.83 %) after 2 s, 232 (2.17 %) after 3 s, none later |
| Why a round took a third second | 86 times fewer than 67 % agreed at 2 s; 146 times the close time was not agreed |
| Agreement at acceptance | 24 proposers in 10,704 rounds, 23 in 11; at least one proposer still disagreeing in 509 rounds; lowest percentage 68 |
| Text the decoder did not know | none |

Two things in the line that mislead, both explained in the note: the `previous ledger
close time resolution: 10ms` value is in seconds, and `createDisputes: new set? 0`
means the set **is** new.

## The two counts side by side

`hbdecode.py` splits each line into clauses with a catalogue of patterns.
`second-opinion.awk` looks for fixed pieces of text with `index()`. Same input,
same figures:

| Figure | `hbdecode.py` (REPORT.md) | awk (`awk-counts.txt`) |
| --- | --- | --- |
| Heartbeat lines | 32379 | `heartbeat_lines=32379` |
| Gaps; shortest and longest in ms | 32378; 998 and 1040 | `gaps=32378` `gap_min_ms=998` `gap_max_ms=1040` |
| Gaps of 1500 ms or more | 0 | `gaps_1500ms_or_more=0` |
| Longest `duration`; 10 ms or more | 18 ms; 1 | `duration_max_ms=18` `duration_10ms_or_more=1` |
| Mode `proposing` | 32379 | `mode_proposing=32379` |
| Phase at start: open, establish | 10716, 21663 | `phase_open_at_start=10716` `phase_establish_at_start=21663` |
| Phase at end: accepted, establish | 10715, 21664 | `finishing_accepted=10715` `finishing_establish=21664` |
| Last clause: accepted to establish, establish to open, open to establish, establish to accepted | 36, 1, 10680, 10714 | `net_accepted_to_establish=36` `net_establish_to_open=1` `net_open_to_establish=10680` `net_establish_to_accepted=10714` |
| Closed because others had; ledgers closed | 10716; 10716 | `why_others_closed=10716` `ledgers_closed=10716` |
| Closes with transactions | 1970 | `closed_with_transactions=1970` |
| `since close` below zero | 2003 | `since_close_negative=2003` |
| Largest `proposersClosed`; smallest `proposersValidated` | 24; 19 | `proposers_closed_max=24` `proposers_validated_min=19` |
| `createDisputes` calls; new; identical; compared; disputed transactions | 98450; 9615; 9291; 324; 354 | `create_disputes_calls=98450` `new_sets=9615` `identical_sets=9291` `compared_sets=324` `disputed_transactions=354` |
| Establish outcomes: first second, no consensus yet, waiting for close time | 10716, 86, 146 | `min_not_reached=10716` `no_consensus_yet=86` `tx_not_ct=146` |
| `No close time consensus` clauses; position changes; `Not pausing (early)` | 148; 310; 10947 | `no_close_time_clauses=148` `position_changes=310` `pause_early=10947` |
| Rounds accepted; establish length shortest and longest in ms | 10715; 2000 and 3010 | `rounds_accepted=10715` `establish_ms_min=2000` `establish_ms_max=3010` |
| Fewest agreeing; rounds with a proposer not agreeing | 16; 509 | `agree_min=16` `accepted_with_a_proposer_not_agreeing=509` |
| Establish length 2 s, 3 s | 10483, 232 | `establish_seconds_2=10483` `establish_seconds_3=232` |
| `convergePercent_` 40, 60 | 10483, 232 | `converge_percent_40=10483` `converge_percent_60=232` |
| Proposers 23, 24 | 11, 10704 | `proposers_23=11` `proposers_24=10704` |

The awk script agreed with the decoder on its first run. The 45th value,
`other_lines=0`, matches "Other lines (ignored) | 0".

## How it was checked

- `python3 selftest.py`: 165 checks, 0 failed ([`sample-run/selftest.txt`](sample-run/selftest.txt)).
  History: the first run had 157 checks and 1 failure, a wrong expectation of mine
  (the order of equal rows in the unrecognised-text table); the decoder was right.
  Writing the mutant list showed five untested things before any mutant ran (a
  percentile rule, a decimal point in unknown text, equal longest durations, a file
  that starts mid-round, the previous-ledger column), which added 8 checks, and three weak spots in the
  fixture (a line with `No close time consensus` but no wait, an establish length
  that is not a whole second, JSON with a full stop inside), which changed three
  fixture lines.
- `python3 mutants.py`: 228 changes, 228 caught ([`sample-run/mutants.txt`](sample-run/mutants.txt)).
  The first run caught 226. The two survivors were real gaps in the fixture: it had
  as many unreadable heartbeat lines as other lines (2 and 2), which hid a swap, and
  the participants of every round equalled its proposers. One line was added and one
  number changed. 73 of the 228 make one clause of the catalogue unmatchable each;
  the other 155 are written by hand.
- `sh check-refs.sh`: 129 references checked, 0 problems ([`sample-run/refs.txt`](sample-run/refs.txt)).
- `sh reproduce.sh`: report and CSV files re-derived and identical.

## Limits

- One node, nine hours, one network. 38 of the 73 clauses of the catalogue occur in
  the sample; the other 35 are covered only by the fixture, with texts copied from
  the source (the report's "Clauses seen" table and `sample-run/RUN-NOTES.md` say
  which).
- Clauses that carry JSON (wrong ledger, expired, unable to reach consensus) are
  recognised by their fixed start and by the clause the source writes next; they
  were never seen live.
- A "round" is counted from the heartbeat that closes the ledger to the heartbeat
  with `Converge cutoff`. Times are those of the heartbeat lines, so they are exact
  to the second the timer ran, not to the event.
- The percentile is nearest-rank (the median of an even count is the lower middle
  value); gaps are rounded to milliseconds, halves up.

Work done by Claude Code under the operator's direction.
