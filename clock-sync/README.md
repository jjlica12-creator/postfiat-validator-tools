# clock-sync

A clock and time-sync runbook for Post Fiat validators, and a checker that grades a host against it.

1. **[RUNBOOK.md](RUNBOOK.md)**: why clock error matters to a validator (with the relevant constants linked to the node's source), 15 read-only signals, thresholds for OK / WARN / FAIL, and a 13-row table from symptom to a safe next step. Every step that would change the host is marked "Operator decision, not done here".
2. **`thresholds.json`**: the rules, thresholds and decision table as data. `RUNBOOK.md` is generated from it and `runbook.tmpl.md`, so the document and the checker cannot drift apart.
3. **`clocksync.py`**: takes a snapshot of a host, grades it, and prints the decision rows that apply.

Everything is read-only. `collect` runs `systemctl show`, `timedatectl show`, `chronyc -c tracking` and `chronyc -c sources`, reads one file under `/sys`, and calls `adjtimex(2)` with `modes=0`, which only reads. With `--live-exec` it also sends `server_info` (no parameters) and `ledger` (with `ledger_index` only, so headers without transactions) to the node; any other method or parameter is refused before it is sent. Names and addresses of time servers, node keys, hashes and peers are not stored in the snapshot.

Python 3.8+ standard library only. `run_live.sh` also uses `jq` for its cross-check. Linux only (`adjtimex`, `/sys`).

## Use

```bash
python3 clocksync.py replay                # every rule against hand-written cases; offline
python3 selftest.py && python3 mutants.py  # offline tests (mutants.py takes about 5 minutes)
```

On a validator host (this example reaches the admin port through Docker):

```bash
python3 clocksync.py collect \
  --live-exec "sudo docker exec -i postfiatd curl -s -m 10 localhost:5005 -d @-" \
  --out snapshot.json
python3 clocksync.py grade --snapshot snapshot.json --out result.json
bash run_live.sh my-run    # the same, with a cross-check, a control, scans and hashes
```

`--live-exec` is any command that takes one JSON-RPC request on standard input and prints the response. Without it only the host is checked and the five node rules are `N/A`. `--ledgers` sets how many validated ledger headers are read (default 20).

`grade` prints one line per rule, then the decision rows that apply, and exits 0 when everything is OK, 1 when the worst state is WARN, 2 when it is FAIL, 3 when nothing is worse than UNKNOWN, and 4 on bad input. That makes it usable from cron or a systemd timer: alert on a non-zero exit.

## States

| State | Meaning |
| --- | --- |
| `OK` | Neither condition holds. |
| `WARN` / `FAIL` | The rule's warn / fail condition holds. FAIL is checked first. |
| `UNKNOWN` | The snapshot lacks what the rule needs: a command failed, a field is missing or has the wrong type. Never reported as OK. |
| `N/A` | The part was not collected on purpose: `chronyc` is not installed, or the node was not asked. |

One exception to "missing is never OK", by design: the node sends `close_time_offset` only when it is 60 s or more, so its absence is read as 0. The rule is UNKNOWN when `server_info` as a whole is missing.

## Changing thresholds

The values are suggestions. Put your own in a file and pass it with `--config`; only `warn` and `fail` values can be changed, not the comparison:

```json
{"rules": {"chrony_reachable_sources": {"warn": 0}, "chrony_abs_offset_ms": {"warn": 50, "fail": 500}}}
```

To change the document as well, edit `thresholds.json` and run `python3 clocksync.py render`. `render --check` exits 1 when `RUNBOOK.md` is out of date.

## How it is tested

- **`fixtures/cases.json`**: 106 cases written by hand before the first replay. Each is a base snapshot plus a few changed fields, with the states, decision rows and exit code it must produce. Every numeric threshold has a case exactly at the value and one just on the safe side.
- **`replay`** also checks coverage: every rule must be seen as OK, UNKNOWN, each level it has, and N/A where that applies; every decision row must be reached; every WARN or FAIL a rule can produce must have a decision row.
- **`selftest.py`** (220 checks): the data file and 23 ways it must be rejected (including a changing command such as `chronyc makestep` listed as a read-only check), the runbook against the data, the replay, and negative controls: removing any rule, either level of a two-level rule, or any decision row, or moving any numeric threshold by one, must make the replay fail; removing a rule's non-OK cases must make coverage complain. The collector is tested with recorded command output under `fixtures/commands/` (invented names such as `time-a.example`), including the failure paths.
- **`mutants.py`**: 78 single-line faults put into `clocksync.py`, one at a time. Each must be caught by a failed check, not by a crash.

## Sample run

[`sample-run/`](sample-run/) holds one live run on a testnet validator (postfiatd 1.0.9 in Docker): `live_run.txt` (the transcript of `run_live.sh`), `snapshot.json`, `result.json`, `grade.txt`, and the outputs of the self-test (on the Mac and on the validator host), the replay and the mutant run. The container's start time and restart count, and the time service's state, are printed before and after and compared.

## Limits

- Only chrony is parsed in detail. On hosts with `systemd-timesyncd` or `ntpd` the six chrony rules are `N/A`; the kernel, clocksource and node rules still work. This was not tried on such a host.
- The node rules are coarse (whole seconds) and `validated_close_lag_s` cannot tell a fast clock from stalled ledgers by itself; decision row D09 separates them using the other rules.
- `node_vs_host_clock_ms` includes the time the RPC call takes to start (tens of milliseconds through `docker exec`). It is meant to catch differences of half a second and more.
- Source constants were read at one commit of the main branch of `postfiatorg/postfiatd`, linked in the runbook, not at a release tag.
- The thresholds are starting values chosen well away from normal figures on one host, not derived from measurements across the network.
- Leap-second and fallback-clocksource rows are written from documentation; neither condition was observed.
