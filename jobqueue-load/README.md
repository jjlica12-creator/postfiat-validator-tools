# jobqueue-load: the node's job queue and load figures, explained and checked

The admin `server_info` reply of a Post Fiat node has a `load` section that lists job types with
figures such as `per_second`, `avg_time`, `peak_time` and `over_target`. This folder holds:

- [`REFERENCE.md`](REFERENCE.md): a plain-language reference to that section for postfiatd 1.0.9.
  All 46 job types with their limits and latency targets, what each field means and how the node
  computes it, when the node logs a slow job, when it raises its own load factor, and what the
  "Server stalled" lines mean. Every statement links to the source line it comes from.
- [`jobs.json`](jobs.json): the one data file the reference is generated from and the checker reads
  (job types, thresholds, 58 source citations).
- [`jqload.py`](jqload.py): the generator and a read-only checker. Python 3 standard library only.

Read-only: the tool reads a saved reply and a log file and prints. It never calls the node itself.

## Use

```bash
# on the validator host: save the reply (admin port, read-only method) and keep only the load fields
sudo docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}' > raw.json
python3 jqload.py extract raw.json > info.json      # drops keys, peers and everything not about load
python3 jqload.py check info.json                   # 9 rules on the reply
python3 jqload.py check info.json --log debug.log   # plus 4 rules on a log file or excerpt
```

Exit code: 0 OK, 1 WARN, 2 HIGH, 3 UNKNOWN (the reply could not be graded), 4 file not readable.
`--json FILE` also writes the grades and figures as JSON. The rules and their thresholds are listed
at the end of [`REFERENCE.md`](REFERENCE.md); [`run_live.sh`](run_live.sh) does the steps above in
one go and cross-checks the figures with `jq` and `grep`.

Other commands:

```bash
python3 jqload.py reference > REFERENCE.md                 # regenerate the reference from jobs.json
python3 jqload.py refs --fetch                             # compare every citation with the source at the tag
python3 jqload.py model --rate 10 --latency 400            # replay the node's counters for a steady stream of jobs
python3 selftest.py                                        # the tests
python3 mutants.py                                         # the mutation check of the tests (a few minutes)
```

## What reading the source showed

These are readings of the linked source lines, replayed by `jqload.py model`. They were not measured
on a loaded node: the validator used for the live run was idle in every one of these figures.

- `per_second` reads low. The counter loses a quarter *rounded up* each second, so ten jobs a second
  settle at 9 and one job a second shows nothing.
- `avg_time` is not a plain average. With ten 400 ms jobs a second it settles near 105; with one
  1000 ms job a second it climbs towards 1000. It is only meaningful next to the type's own target.
  `peak_time` is the figure that shows how slow a job really was.
- Eleven job types are timing-only (limit 0): `peerCommand`, `SyncReadNode`, `WriteNode` and others
  never have `waiting` or `in_progress`.
- 22 of the 46 types have no latency target at all and can never be `over_target`, however slow.
- `clientRPC` with `in_progress: 1` in a reply is the `server_info` call itself.
- The first second in which a job type is over target does not raise the load factor; the second
  one in a row does, by a quarter. `load_factor_local` 1.25 therefore means at least two seconds.

## Tests

- `fixtures/cases.json`: 87 hand-written cases (a healthy reply, both sides of every threshold and
  target, malformed replies, log lines and lines that only look like them). The expected exit code,
  grades and figures were written before the checker first ran; all 87 matched on the first run
  ([`sample-run/selftest_first_run.txt`](sample-run/selftest_first_run.txt)). Afterwards the two
  lines of `log_io_latency` were swapped and one line was added to `log_stall_near_misses`, both to
  catch a mutant; no expected result was changed.
- `selftest.py`: runs the cases through the command line and checks the counter model against
  figures worked out by hand, the fee ladder, that `REFERENCE.md` is the generated text and has a row
  for every job type, the citation checker with ten controls (a moved line, a changed text, a
  changed limit or target, a job type missing on either side), every threshold moved by one in both
  directions, that every grade of every rule has a case (with two controls), that `extract` drops
  keys, and three real slow-job lines. Result: `87 cases, 173 checks, 0 failed`, on macOS and on the
  validator host ([`sample-run/selftest_host.txt`](sample-run/selftest_host.txt)).
- `jqload.py refs --fetch`: `citations: 105 compared, 0 different` (58 cited lines, 46 job rows and
  one completeness check, against the source at the tag;
  [`sample-run/refs_fetch.txt`](sample-run/refs_fetch.txt)).
- `mutants.py`: 85 hand-picked changes to the checker and the data file, one at a time. Final run:
  84 killed by a failed check, 1 killed only by a crash (M07: without the guard for an entry that
  has no `job_type`, the checker stops with a KeyError), 0 survived
  ([`sample-run/mutants_run.txt`](sample-run/mutants_run.txt)). The first run had 87 mutants and 3
  survivors ([`sample-run/mutants_first_run.txt`](sample-run/mutants_first_run.txt)): M46 (a stall
  line under another log name) survived because the test's near-miss line was dropped by an earlier
  filter, so a near-miss line that passes the filter was added; M54 and M65 changed code that could
  not alter any result (stripping `\r`, which text mode already does, and skipping the decay of
  counters that are still zero), so that code was removed from the checker and the two mutants with it.

## Live run

[`sample-run/live_run.txt`](sample-run/live_run.txt) is the transcript of `run_live.sh` on a
validator (postfiatd 1.0.9, 17 days up) on 2026-12-20 20:43 UTC: one `server_info` call on the
admin port inside the container, one copy of the current log (284,661 lines, 15:00 to 20:43 UTC).
Result: `OVERALL: OK`. 12 job types listed, 4 worker threads, nothing waiting, no type over target,
`load_factor` 1, `io_latency_ms` 1, no slow-job, stall, fee-raise or io-latency line in the log.
15 figures recomputed with `jq` and `grep` all match; a control with a changed figure is reported.
The container's start time, restart count, status and process id are the same before and after.
The raw reply and the log copy were deleted at the end of the run; the kept files hold no keys.

The current log had no slow-job line, so
[`sample-run/real_slow_lines_report.txt`](sample-run/real_slow_lines_report.txt) shows the checker on
[`fixtures/real_slow_lines.log`](fixtures/real_slow_lines.log): three real lines from the same
validator's previous log file (10:21:08 UTC, all between 0.5 and 1 s, grade OK).

## Limits

- The reference describes postfiatd at tag v1.0.9. Another version may have other job types or
  targets; `jqload.py refs --fetch` checks the citations against that tag only, and the checker's
  `unknown_job_types` and `flag_matches` rules are there to notice a node that differs.
- The "What it is" column of the job table is a description written for this reference from each
  job's name and use. Limits and targets are from the source; the descriptions are not quotations.
- The thresholds for `waiting`, `load_factor` (HIGH), `tx_overflow`, `slow_jobs`, `stalls`,
  `fee_raise_lines` and `io_latency_lines` are this tool's choices, not the node's. They are in
  `jobs.json` under `limits` and marked in the rule table.
- One reply is a snapshot of counters that decay within seconds. A quiet reply does not show that
  the node was quiet an hour ago; the log rules cover the past as far as the log file reaches.
- The log rules were tested on hand-written lines in the node's format and on three real slow-job
  lines. No real "Server stalled", "Raising local fee" or "io_service latency" line was available:
  those patterns follow the source text and the general layout of the node's log lines.
- The counter model repeats the arithmetic of the cited lines for jobs that arrive evenly, all at
  once at the start of each second. It was not compared with a node under load.
