# headroom-audit

Read-only audit of the **resource limits a validator process can run into**: which process,
cgroup or kernel limit is closest, with the headroom as a number. For a validator that runs in
Docker (or as a plain process) on Linux with cgroup v2. Python 3 standard library only. It
never writes a sysctl, never signals or restarts anything, and never reads the process
command line, environment or config files.

| File | What it is |
| --- | --- |
| `headroom_audit.py` | `collect DIR` copies raw `/proc`, `/sys` and `docker inspect` facts into a snapshot folder; `audit DIR` grades the snapshot and reads nothing else; `run DIR` does both; `selftest` runs offline. |
| `make_fixtures.py`, `fixtures/` | A synthetic healthy snapshot (`clean/`) and 32 cases (`cases.json`). Each case changes or removes snapshot files and states the expected status of its target check, the exit code and exact numbers. |
| `mutants.py` | 19 copies of the script with one piece of logic broken; the self-test must fail on each by a case assertion. |
| `headroom_runbook.md` | What to do for each WARN / FAIL. |
| `sample/` | Output of one live run (testnet validator, Dec 15, 2026). |

## Checks

A "ratio" check is PASS below 70% used, WARN from 70%, FAIL from 90% (`--warn-pct`, `--fail-pct`).

| Check | Compares | Grading |
| --- | --- | --- |
| `C01_open_files` | open file descriptors vs the process's **soft** `Max open files` | ratio |
| `C02_cgroup_pids` | `pids.current` vs `pids.max` of the process's cgroup | ratio; PASS when `max` |
| `C03_threads` | process threads vs `kernel.threads-max` | ratio |
| `C04_memory_maps` | lines in `/proc/<pid>/maps` vs `vm.max_map_count` | ratio |
| `C05_host_memory` | `MemAvailable` vs `MemTotal` | WARN below 15% available, FAIL below 5% |
| `C06_process_rss` | `VmRSS` vs `MemTotal` | ratio |
| `C07_swap` | swap used vs `SwapTotal`, and the process's `VmSwap` | ratio; WARN when the process has pages swapped out; PASS with a note when the host has no swap |
| `C08_cgroup_memory` | `memory.current` vs `memory.max` | ratio; PASS when `max` |
| `C09_oom` | `oom_kill` in the cgroup's `memory.events`, `oom_score_adj` | FAIL on any recorded OOM kill, WARN when `oom_score_adj` > 0, UNKNOWN when `memory.events` (or its `oom_kill` line) is not in the snapshot; `oom_score` is shown for information |
| `C10_conntrack` | `nf_conntrack_count` vs `nf_conntrack_max` | ratio; NOT_APPLICABLE when conntrack is not loaded |
| `C11_system_files` | allocated file handles vs `fs.file-max` (whole host) | ratio |
| `C12_listen_backlog` | `net.core.somaxconn` | WARN below `--min-somaxconn` (512) |
| `C13_transparent_hugepage` | selected THP mode | WARN when `always` |

A value that is missing from the snapshot or cannot be parsed gives `UNKNOWN`, never PASS.
Exit code: 0 all PASS, 1 any WARN or UNKNOWN, 2 any FAIL. Every check prints the raw snapshot
lines it used, and the report ends with the tightest limits, highest used share first.

## Use

```bash
sudo python3 headroom_audit.py run /tmp/headroom-snap --container postfiatd --json result.json
python3 headroom_audit.py audit /tmp/headroom-snap        # again later, no root, no host access
python3 headroom_audit.py selftest && python3 mutants.py
```

`collect` needs root only to count another user's `/proc/<pid>/fd` entries. It stores counts,
not the file descriptor targets or the memory map contents. Use `--pid N` for a process that
is not in Docker.

## Limits

- One process (the container's main PID) plus its cgroup; child processes are only counted in `C02`.
- cgroup v2 only; on cgroup v1 the cgroup checks report NOT_APPLICABLE.
- A snapshot is one moment. Run it from a timer and keep the JSON to see a trend.
- Thresholds are general defaults, not Post Fiat recommendations.
