# oom-drill

A tabletop drill for "the validator host runs out of memory", with a read-only pre-check
script that shows how close each stage of the scenario is on your host today.

| File | What it is |
|---|---|
| `oom_drill.md` | The drill: scenario, roles, five injects with signal, read-only command, decision and owner, safety rules, record template. |
| `oom_precheck.py` | `collect DIR` saves a small snapshot of memory facts; `audit DIR` prints one PASS/WARN/FAIL/UNKNOWN line per check and which injects would fire; `selftest` runs 34 saved fixture cases. Python 3 standard library only. |
| `run_drill.sh` | Runs the live part with every command echoed: before/after `docker inspect`, self-test, collect, audit, cross-check, tamper control, hashes. |
| `crosscheck.sh` | Recomputes the audit's numbers from the raw snapshot with awk and jq and compares them with `result.json`. |
| `mutants.py` | Breaks 12 rules of the script one at a time and confirms the self-test fails each time. |
| `make_fixtures.py`, `fixtures/` | The synthetic healthy host and the cases with their full expected results. |
| `sample/` | `result.txt` and `result.json` from one real run. |

## Use

```
bash run_drill.sh postfiatd 2>&1 | tee transcript.txt      # DOCKER="docker" if you do not need sudo
python3 oom_precheck.py audit run-*/snapshot --mem-warn-pct 20 --swap-warn-pct 25
python3 oom_precheck.py selftest
python3 mutants.py
```

Exit code of `audit`: 2 if any check is FAIL, else 3 if any is UNKNOWN, else 1 if any is WARN, else 0.

## Checks

| Check | Reads | WARN | FAIL |
|---|---|---|---|
| C01 mem_available | `/proc/meminfo` | MemAvailable < 15% of RAM | < 5% |
| C02 swap_used | `/proc/meminfo` | used >= 50%, or no swap configured | >= 90% |
| C03 psi_some_avg60 | `/proc/pressure/memory` | >= 10 | >= 40 |
| C04 psi_full_avg60 | `/proc/pressure/memory` | >= 5 | >= 20 |
| C05 kernel_oom_kills | `/proc/vmstat` `oom_kill` | | >= 1 since boot |
| C06 container_oom | container cgroup `memory.events`, `docker inspect` `OOMKilled` | | any kill seen |
| C07 container_rss | `/proc/<pid>/status` `VmRSS` | >= 70% of RAM | >= 90% |
| C08 container_run | `docker inspect` | RestartCount >= 1, or up < 60 min | not running |
| C09 server_state | `server_info` RPC | connected, syncing, tracking | anything else that is not full, proposing or validating |

A value that cannot be read gives UNKNOWN, never PASS. For C06 a kill seen in one source is
FAIL even if the other source is unreadable.

## Limits

- It is a snapshot. It does not watch over time and it sends no alerts.
- Thresholds are starting points for a 4 GB host; set your own with flags.
- `collect` needs permission to run `docker inspect` (use `--docker "sudo docker"`). It never runs `docker exec`.
- From the Docker host, the RPC port may report `full` for a validator that is `proposing`; both count as healthy.
- The OOM path itself is not exercised: no process is killed and no memory is stressed.
