# log-fieldguide

A plain-language field guide to the lines a healthy `postfiatd` validator writes to
`debug.log`, and a small checker that measures how much of a real log the guide explains.

- [`GUIDE.md`](GUIDE.md): the guide. 31 line types: what each line means, how often to
  expect it per validated ledger, and what it suggests when it is missing or far more
  frequent. Each type links to the line of the node's source that writes it.
- [`types.json`](types.json): the data file the guide is generated from. One entry per
  line type: partition, severity, pattern, example, meaning, expected range per ledger.
- [`logguide.py`](logguide.py): `guide` prints the guide from the data file; `check`
  reads a log and reports coverage; `excerpt` prints a few rounds with keys, account
  addresses and IP addresses replaced. Python 3 standard library only.
- [`selftest.py`](selftest.py) and [`fixtures/`](fixtures/): 11 small log files with the
  expected figures in [`fixtures/cases.json`](fixtures/cases.json).
- [`run_live.sh`](run_live.sh): one read-only run on a validator host, with grep
  cross-checks.
- [`sample-run/`](sample-run/): the outputs of two real runs.

## Use

```
python3 logguide.py check /path/to/debug.log
sudo docker exec postfiatd cat /var/log/postfiatd/debug.log | python3 logguide.py check -
python3 logguide.py excerpt /path/to/debug.log --rounds 2
python3 logguide.py guide > GUIDE.md
python3 selftest.py
```

`check` only reads the log. It prints, and with `--json FILE` saves:

- lines in total, lines it could parse, lines that match a documented type, lines that do
  not, and the coverage in per cent;
- the number of validated ledgers in the file (counted by `Advancing accepted ledger to N`);
- for every documented type its count, its rate per ledger and a grade against the range in
  `types.json`: `OK`, `LOW`, `HIGH`, `ABSENT` (expected but not there), `UNKNOWN` (fewer
  ledgers than `--min-ledgers`, default 20) or `NO_EXPECTATION` (a type that does not follow
  the ledger rhythm);
- the most common lines the guide does not cover, with numbers, hashes, keys, account
  addresses and IP addresses replaced.

Exit code 0 is PASS: every graded type is in its range and coverage is at least
`--min-coverage` (default 99). Exit 1 is ATTENTION, 2 is UNKNOWN, 3 is a usage or data
error. PASS says that the log has the shape of a normal consensus log. It does not
prove the validator is healthy; use the node's `server_info` for that.

## Tests

`python3 selftest.py` runs the real command line on every fixture and compares the exit
code, the five line totals, the ledger count, the coverage, the count of every type and the
grade of every type with `fixtures/cases.json`. Negative controls: a line of a type the
guide does not list, a missing expected type, too many dispute lines, too few validation
lines, a rate just over its limit (and the same rate exactly on the limit, which passes),
no ledgers, an empty file. It also checks that each example in `types.json` matches its own
type and no other, that `GUIDE.md` is exactly what the data file generates, that keys,
account addresses and IP addresses never reach the output, and that a deliberately wrong
expectation is reported.

The fixture files are static text. They were laid out with a short throwaway script from
line formats typed by hand; they are not copies of a real log, and the keys in them are
made-up short strings. The expected figures in `cases.json` were worked out by hand before
the first run.

## Sample run

`sample-run/` holds two runs of `run_live.sh` on one Post Fiat testnet validator
(postfiatd 1.0.9) on 20 December 2026:

| File | What it is |
| --- | --- |
| `live_current.txt`, `current_report.txt`, `current_result.json` | the current `debug.log`: 59,632 lines, 1,480 ledgers, about 75 minutes |
| `live_previous.txt`, `previous_report.txt`, `previous_result.json` | the log file before it: 476,335 lines, 10,718 ledgers, 9 hours |
| `previous_round_only_report.txt` | the same 9-hour file checked with only the 20 types of the first draft |
| `excerpt_two_rounds.log` | two consecutive rounds from the current log, masked |
| `selftest_host.txt` | the self-test on the same host |

The guide was written from these two files, so its coverage of them (100 per cent) says
that nothing in them was left unexplained, not that it will cover every log. The first
draft had the 20 types of an ordinary round and covered 476,305 of the 476,335 lines of the
9-hour file (99.9937 per cent); the 30 lines left over were 13 kinds of peer, job-timing and
manifest lines, shown in `previous_round_only_report.txt`, and became 11 more types.

The raw log is not published because it holds validator keys, account addresses and peer
addresses. `result.json` records its SHA-256.

## Limits

- Built from one validator, one build (1.0.9), the default log level and about 10 hours of
  a calm network. Other conditions will show line types that are not listed; `check` lists
  them so they can be added.
- The ranges fit a network with a 25-member trusted list, a quorum of 17 and a ledger about
  every 3 seconds. They are data: edit `types.json` for another network.
- Rates are averages over the whole file. A short problem inside a long file can hide in
  the average; check a shorter stretch of the log to see it.
- One documented type, `slow_job_warn`, was not seen in either file. It is described from
  the source code.
