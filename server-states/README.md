# server-states

A plain-language reference to the states a `postfiatd` node reports in `server_info`
(`disconnected`, `connected`, `syncing`, `tracking`, `full`, `validating`, `proposing`) and
to its `state_accounting` block, and a small checker that grades a saved or live
`server_info` reply against the reference.

- [`REFERENCE.md`](REFERENCE.md): the reference. What each state means, what brings the
  node into it, what is normal after a start, which changes of state need a look, what each
  field of the accounting counts, and the limits the checker uses. Every statement about
  the node links to the line of its source that it rests on (tag `v1.0.9`).
- [`states.json`](states.json): the data file the reference is generated from: 7 states
  (5 counted modes and 2 labels), 11 changes of state, 6 fields, 37 source lines, 8 rules
  and 9 limits.
- [`statecheck.py`](statecheck.py): `check` grades a reply, `extract` prints only the
  fields the checker reads, `reference` prints the reference, `refs` compares the cited
  source lines with a copy of the source. Python 3 standard library only.
- [`fixtures/cases.json`](fixtures/cases.json) and [`selftest.py`](selftest.py): 57
  hand-written cases with their expected results.
- [`mutants.py`](mutants.py): 60 deliberate one-line changes to the checker or its limits;
  the self-test has to fail on each.
- [`run_live.sh`](run_live.sh): one read-only run on a validator host, with jq and grep
  cross-checks.
- [`sample-run/`](sample-run/): the outputs of one real run.

## Use

```
sudo docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}' > reply.json
python3 statecheck.py check reply.json
python3 statecheck.py check reply.json --log /path/to/debug.log --json result.json
python3 statecheck.py check reply.json --role node      # a node that is not a validator
python3 statecheck.py extract reply.json > shareable.json
python3 statecheck.py reference > REFERENCE.md
python3 selftest.py
```

`check` only reads its input. It prints the time and the number of entries per mode, the
share of each mode, the time to the first `full`, the length of the current stretch, the
number of exits from `full` and of disconnects, and a grade for each rule in section 6 of
the reference. Exit code 0 is OK, 1 WARN, 2 FAIL, 3 UNKNOWN, 4 a usage error or input
that is not JSON.

`extract` keeps `build_version`, `server_state`, `server_state_duration_us`,
`initial_sync_duration_us`, `uptime`, `time` and `state_accounting` and drops everything
else, so its output holds no keys and can be shared. `check` gives the same report on it.

## When did the node last leave proposing?

`state_accounting` cannot answer that on its own, and this was the main thing learned from
reading the source: the node counts five modes, and `proposing` and `validating` are not
among them. Both are labels an admin connection sees on the mode `full`
([NetworkOPs.cpp#L1176](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L1176)).
So `server_state_duration_us` on a proposing validator is the time since it last entered
`full`, not the time it has been proposing. The checker therefore reports two things:

- from the accounting: how long the node has been in `full` without a break, and how many
  times it left `full` since the start (each of those is also an exit from proposing);
- with `--log`: the rounds in which the node left the proposer role while staying in
  `full`, counted from the log line `Consensus mode change before=proposing, after=...`,
  with the time of the last one.

Without `--log` the report says that exits inside `full` are not visible.

## Tests

`python3 selftest.py` runs the real command line on each case in `fixtures/cases.json` and
compares the exit code, the overall grade, the grade of every rule and the listed figures.
The expected results were written by hand before the first run. The cases include a node
stuck in `syncing`, a node one minute after a start, a validator that left `full` six
times in two days, a reply without `state_accounting`, one with a mode missing, with a
number that is not whole, an error reply, text that is not JSON, and for every numeric
limit one case exactly on the limit and one just past it. Eight cases come with a short
log. The self-test also checks that `REFERENCE.md` is exactly what the data file
generates, that every limit is named in a rule, that every grade a rule can give is
expected by at least one case (and that this check notices a removed case), that a wrong
expectation is reported, and that key fields in the input never reach the output.

`python3 mutants.py` copies the folder, makes one change and runs the self-test, 60 times.
Result of the run on this commit: see `sample-run/mutants.txt`.

`python3 statecheck.py refs --source-dir DIR` compares each of the 37 cited lines with the
text expected there; `sample-run/refs_check.txt` is that check against the six cited files
at tag `v1.0.9`.

## Sample run

`sample-run/` holds one run of `run_live.sh` on one Post Fiat testnet validator
(postfiatd 1.0.9) on 20 December 2026:

| File | What it is |
| --- | --- |
| `live_run.txt` | the transcript: tool hashes, the extracted reply, the report, 10 cross-checks with jq and grep, a control, the key scan, the container state before and after |
| `server_info_extract.json` | the reply reduced by `extract` |
| `report.txt`, `result.json` | the checker's report |
| `selftest_host.txt` | the self-test on the same host |
| `mutants.txt` | the mutation run |
| `refs_check.txt` | the cited source lines compared with the source |

The raw reply and the log copy are not published: they hold the validator's keys and peer
addresses.

One thing the real reply showed that the first version of the checker got wrong: the time
to the first `full` was 1 microsecond more than the durations before it added up to (the
node rounds each stretch down separately), so the checker printed "-1e-06 s outside full".
The share is now capped at 100 % and the time outside `full` at zero, with two cases for it.

## Limits

- The limits (for example 300 s outside `full` before FAIL, 0.1 exits per day) are
  choices made for this reference, not values from the node. They are in `states.json`.
- The counters start again at zero with every restart, so the checker sees only the time
  since the last start. A node that is restarted often always looks young.
- The log part depends on the wording of one log line at info level and on how far back
  the log file goes; the sample run's file covered about 100 minutes.
- Written and run against one validator and one build (1.0.9). On that node every mode
  had been entered exactly once, so the cases for a node that drops out are hand-made, not
  recorded.
- The checker says how the node's state has been. It does not say whether the node's
  validations agreed with the network.
