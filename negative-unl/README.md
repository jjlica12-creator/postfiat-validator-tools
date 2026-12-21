# negative-unl

A runbook and a read-only status checker for the Negative UNL on Post Fiat.

- [`RUNBOOK.md`](RUNBOOK.md): what the Negative UNL is, how a validator gets on and off
  it, what it does to quorum on Post Fiat, how to check, and what an operator should and
  should not do. Every rule is linked to the line of the `postfiatd` v1.0.9 source it
  comes from (44 citations in 11 files, kept as data in [`refs.json`](refs.json)).
- [`nunl.py`](nunl.py): the checker. Python 3 standard library only. It reads saved
  replies of read-only admin calls and reports who is disabled, since which ledger and
  for how long, changes waiting for the next flag ledger, the quorum the node reports
  against what the rule gives, and whether the operator's own key is affected. Grades
  OK / WARN / FAIL with a reason per line; exit code 0 / 1 / 2.
- [`run_live.sh`](run_live.sh): collects the replies on a validator host, runs the
  checker, cross-checks its figures with `jq` on the raw replies and deletes the raw
  replies. Read-only: `server_info`, `validators`, `ledger_entry`, `ledger`.

## Use

    bash run_live.sh                      # on the validator host; needs docker, jq, python3
    python3 nunl.py check bundle.json     # on a saved bundle, anywhere
    python3 nunl.py table 25              # quorum for every number of disabled validators
    python3 nunl.py refs --fetch          # compare every citation with the source (needs gh)
    python3 selftest.py                   # offline self-test
    python3 selftest.py --write-case own_disabled > case.json && python3 nunl.py check case.json
    python3 mutants.py                    # mutation check of the self-test (about 20 s)

`extract` replaces every validator key by a short id (`k_` plus 12 hex digits of the
SHA-256 of the key), so bundles, reports and results hold no full key.

## Sample run (testnet validator, 21 December 2026, 01:39 UTC)

[`sample-run/live_run.txt`](sample-run/live_run.txt) is the transcript;
[`bundle.json`](sample-run/bundle.json), [`report.txt`](sample-run/report.txt) and
[`result.json`](sample-run/result.json) are its outputs.

    Negative UNL status: WARN
      input     OK   bundle is well formed
      node_copy OK   validators call and ledger object list the same 1 key(s)
      disabled  WARN 1 validator(s) disabled: k_e7f457f8c2e3 since ledger 9060352 (24555 ledgers, 20.6 h estimated)
      pending   OK   no change is waiting; next flag ledger 9084928 in 21 ledgers, about 1 min
      cap       OK   1 of at most 7 UNL validators are disabled
      quorum    OK   quorum 17 as the rule gives for 24 of 25 validators counting; 7 more can drop out (without the Negative UNL: quorum 17 of 25)
      own_key   OK   own key k_f328493b933d is on the UNL and neither disabled nor about to be

One UNL validator had been disabled for about 20.6 hours; the validator the run was made
on was not affected. 14 figures were cross-checked with `jq` and shell arithmetic on the
raw replies, 0 mismatches, and a control with one changed figure was reported as a
mismatch. The container's start time, restart count, status and PID were the same before
and after. "20.6 h" is an estimate: the node keeps about 700 ledgers of history and no
longer held ledger 9060352, so the time is 24,555 ledgers at the pace of the 235 ledgers
since the last flag ledger (710 s).

## What the checks are

- **Self-test** ([`selftest.py`](selftest.py)): 79 hand-written cases in
  [`fixtures/cases.json`](fixtures/cases.json), each a complete input with the expected
  overall grade, grade per line, figures and exit code (47 graded cases, 32 malformed
  inputs), written by [`make_cases.py`](make_cases.py). Plus the quorum arithmetic against
  1,890 rows produced by the node's expression compiled as C++
  ([`fixtures/quorum_table.cpp`](fixtures/quorum_table.cpp)), key decoding, `extract` on
  replies built at run time, the commands and the citations in the runbook. 784 checks.
  [`sample-run/selftest_host.txt`](sample-run/selftest_host.txt) is the run on the host.
- **Mutation check** ([`mutants.py`](mutants.py)): 95 single changes to `nunl.py`, each
  must make the self-test fail. Final run: 95 killed by a failed check
  ([`sample-run/mutants_run.txt`](sample-run/mutants_run.txt)).
- **Citations**: `nunl.py refs --fetch` fetched the 11 source files at the cited commit:
  44 checked, 0 mismatches ([`sample-run/refs_fetch.txt`](sample-run/refs_fetch.txt)).

## What went wrong on the way (kept on purpose)

- The first trial on the host ([`sample-run/trial_run_first.txt`](sample-run/trial_run_first.txt))
  failed: two letters of the base58 alphabet were swapped in the first draft, so 20 of 25
  real keys failed their checksum, and the header of the ledger the validator was disabled
  in was no longer on the node. The alphabet is now compared with the one the earlier
  tools in this repository use, and the missing header became the `estimated` path.
- The first self-test run
  ([`sample-run/selftest_first_run.txt`](sample-run/selftest_first_run.txt)) had 69 cases, all passing (708 checks); a run before the runbook was written had failed
  the two checks that read the runbook.
- The first mutation run ([`sample-run/mutants_first_run.txt`](sample-run/mutants_first_run.txt)):
  96 mutants, 84 killed, 3 killed only by a crash, 9 survived. The survivors showed
  missing cases (time-unit boundaries, the pace taken from the oldest header, two lists
  of the same length with different keys, a missing list threshold, an open ledger among
  the headers, equal close times, the exit code of `refs`); 10 cases and 4 checks were
  added. One mutant whose only possible outcome is a crash was dropped from the list.

## Limits

- Rules as read from the source at tag v1.0.9; see the limits section of the runbook.
- The quorum arithmetic was checked against the expression compiled with Apple clang on
  x86-64, not against the node's own binary. On the live node the rule and the reported
  quorum agreed (17).
- One node, one run. Only the `WARN` for a disabled validator and the `OK` lines were
  seen on live data; the other grades are shown by the cases only.
- Validation counts per validator are not published by the node, so the checker cannot
  say how close a validator is to being disabled or re-enabled.

Written and run with Claude Code under the operator's direction.
