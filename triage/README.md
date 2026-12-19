# triage

Two things that tie the other folders together:

1. **[TRIAGE.md](TRIAGE.md)**: a guide from a symptom ("not proposing", "peers falling", "disk filling", ...) to the first read-only command, how to read its result, the next safe action and which tools to try after it. Every tool folder in the repo is either used by a symptom or listed with the reason it is not, and the symptoms the repo has no tool for are listed too.
2. **`run_selftests.py`**: finds and runs every tool's offline self-test and writes one results file. The guide's coverage table and all its numbers are generated from that file.

Plus **[WALKTHROUGH-dec3-reboot.md](WALKTHROUGH-dec3-reboot.md)**: the guide applied on paper to a real event (a host reboot on 2026-12-03), using only data already published in `incident-timeline/sample/`.

Nothing here talks to a validator. The self-tests run on made-up fixtures.

## Files

| File | What it is |
| --- | --- |
| `run_selftests.py` | `run`, `list`, `guide`, `compare`. Python 3.8+ standard library only. |
| `overrides.json` | The three special cases: two self-tests that need arguments, one that is not run because it is a live check. |
| `symptoms.json` | The guide's content: symptoms, commands, meanings, actions. Written by hand, checked by the runner against the repo. |
| `TRIAGE.md` | Generated from `symptoms.json` and `selftest_results.json`. Do not edit by hand. |
| `make_walkthrough.py`, `WALKTHROUGH-dec3-reboot.md` | The paper walk-through and the script that writes it from published sample data. |
| `selftest.py` | Tests for the runner itself, on made-up repos in a temp folder. |
| `mutants.py` | Breaks the runner in one place at a time and checks that `selftest.py` fails on each through a failed check. |
| `crosscheck.sh` | Recounts the results file with `jq` and recomputes every recorded file hash with `shasum`; also checks the guide's rows against the results. |
| `selftest_results.json` | Results of the run on this repo. |
| `sample/` | `run_transcript.txt` (the run), `selftests_full_output.log` (every self-test's output, paths replaced), `runner_selftest_output.txt`, `runner_mutants_output.txt`, `rebuild_check.txt` (same tree at another path, compared), `crosscheck_output.txt`, `container_before_after.txt`. |
| `SHA256SUMS` | Hashes of every file in this folder. Check with `cd triage && shasum -a 256 -c SHA256SUMS`. |

## Use

```bash
python3 triage/run_selftests.py list                      # what would be run, runs nothing
python3 triage/run_selftests.py run --out triage/selftest_results.json --log /tmp/selftests.log
python3 triage/run_selftests.py guide                     # writes triage/TRIAGE.md
python3 triage/make_walkthrough.py                        # writes triage/WALKTHROUGH-dec3-reboot.md
python3 triage/selftest.py && python3 triage/mutants.py   # the runner's own tests
```

`run` exits 0 when every self-test that ran is PASS, 1 on a FAIL, TIMEOUT or ERROR, 3 when the worst result is UNKNOWN (exit code 0 but no test count could be read), 2 on a usage or input error.

## Check the published results on your own machine

```bash
git clone https://github.com/jjlica12-creator/postfiat-validator-tools && cd postfiat-validator-tools
python3 triage/run_selftests.py run --out /tmp/mine.json
python3 triage/run_selftests.py compare triage/selftest_results.json /tmp/mine.json
python3 triage/run_selftests.py guide --results triage/selftest_results.json --out /tmp/TRIAGE.md && cmp /tmp/TRIAGE.md triage/TRIAGE.md
python3 triage/make_walkthrough.py --out /tmp/W.md && cmp /tmp/W.md triage/WALKTHROUGH-dec3-reboot.md
sh triage/crosscheck.sh                                   # needs jq
(cd triage && shasum -a 256 -c SHA256SUMS)
```

`--out` is a file in every command. `compare` prints `SAME` when every field matches after leaving out the ones that change on every run (`generated_utc`, `python`, `platform`, `repo_commit`, `repo_dirty`, `duration_s`, `duration_s_total`); otherwise it lists each differing field with the tool's name. Statuses, test counts, commands, file hashes and the hash of each self-test's output are all compared.

## What is in the results file

Top level: `tool`, `version`, `generated_utc`, `python`, `platform`, `repo_commit`, `repo_dirty`, `timeout_s`, `net_guard`, `summary`, `tools`.

`summary`: `tools`, `with_selftest_run`, `pass`, `fail`, `unknown`, `timeout`, `error`, `not_run`, `no_selftest`, `tests_run_total`, `tests_failed_total`, `tools_that_changed_files`, `duration_s_total`, `overall`, `exit_code`.

Each entry of `tools`: `tool`, `status`, `discovery` (`selftest_file`, `subcommand`, `choice`, `flag`, `override` or `none`), `command`, `setup`, `exit_code`, `tests_run`, `tests_failed`, `count_source` (`summary_line`, `counted_lines` or `none`), `summary_line`, `duration_s`, `selftest_entry`, `selftest_entry_sha256`, `tool_scripts` (each with `file` and `sha256`), `files_changed`, `output_lines`, `output_sha256`, `reason`.

## How a self-test is found

First match wins, per folder: an entry in `overrides.json`; a file named `selftest.py`; a script with a `selftest` or `self-test` command (an `add_parser` call or a `choices` list); a script with a `--self-test` flag; otherwise `NO_SELFTEST`. Helper scripts (`selftest.py`, `mutants.py`, `crosscheck.py`, `make_*.py`, `test_*.py`) are not searched for a command or flag.

## How tests are counted

The runner does not know each tool's output format. It looks for a summary line among the last five non-empty lines (`13/13 cases passed`, `56 of 56 passed`, `64 checks, 0 failed`, `282 passed, 0 failed`, `6 checks passed`, `(11 checks)`); if there is none it counts the lines that start with a pass or fail marker (`PASS`, `[PASS]`, `ok`, `CASE PASS` and the matching fail words). `count_source` says which of the two was used, and `summary_line` keeps the line. A self-test that exits 0 without anything countable is `UNKNOWN`, not `PASS`.

## Limits

- The count is read from text. A tool that prints a new summary format would fall back to counted lines or `UNKNOWN`; `selftest.py` holds the formats the repo uses today.
- A passing self-test says the tool handles its fixtures. It does not say the tool's live commands work on your host.
- The proxy guard is a soft guard against stray `urllib` calls, not a sandbox. `net_guard` in the results says so.
- Each self-test's output is kept with the absolute paths of the repo and of the temp folder replaced by `<repo>` and `$TMP`, so `output_sha256` does not depend on where the repo sits. Other machine-dependent text in a self-test's output would still change its hash; today no self-test in the repo prints any.
- `files_changed` compares file hashes in the tool's folder before and after its self-test; writes elsewhere are not seen.
- The guide's commands were checked against each tool's `--help` and README when it was written, and `selftest.py` checks that every first command starts a script that exists in the named folder. It cannot check that the options fit your host.
- `unl-domain-audit` is not run: its self-test is a live check that needs the network and a non-standard package. `log-triage` and `storage-audit` have no self-test. All three are listed in the guide's "Gaps" section by the generator.
