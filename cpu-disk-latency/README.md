# cpu-disk-latency

`perf_latency_report.py` reports whether a validator host has CPU and disk headroom, from the history sysstat already keeps. It reads CPU steal, iowait, CPU busy, load per CPU, disk await and disk %util, per day and per hour of day, and grades each PASS / WARN / FAIL / UNKNOWN. It is aimed at small burstable cloud instances, where steal and burst credit are the usual surprise.

Read-only. Python 3.8+ standard library. It runs no benchmark and does not talk to the node. Needs `sysstat` already collecting on the host (`sadf`); the cross-check needs `awk` and `jq`.

| File | What it is |
| --- | --- |
| `perf_latency_report.py` | the report tool (`audit DIR [--out DIR] [--top N] [--baseline-pct P]`) |
| `collect.sh` | saves `sadf -d` text for every `sa??` file into a snapshot folder; the hostname column is replaced with `host` |
| `selftest.py` | 56 fixture tests built in a temp folder, including the negative controls high-steal, high-disk-await, sample-gap and missing-field |
| `mutants.py` | 36 one-line breakages of the tool; each must make the self-test fail |
| `crosscheck.sh` | recomputes the busiest interval, the highest steal and the highest disk await with `awk` on the raw text and compares with `jq` on `result.json` |
| `run_live.sh` | one full run on a host with before/after container start time and restart count |
| `perf_runbook.md` | one page: thresholds, what to do when steal or disk latency rises, when to resize |
| `sample/` | a real run from Dec 17, 2026 on a 2-vCPU validator host: raw snapshot, `result.txt`, `result.json`, `intervals.csv` (one row per sample), transcript |

## Use

```bash
sh collect.sh run/snapshot
python3 perf_latency_report.py audit run/snapshot --out run/out
sh crosscheck.sh run/snapshot run/out
python3 selftest.py && python3 mutants.py
```

Exit code of `audit`: 0 PASS, 1 WARN, 2 FAIL, 3 UNKNOWN. A gap in the samples is WARN, and a missing file, column or value is UNKNOWN; neither is ever reported as PASS.

## Check the sample yourself

The sample output can be rebuilt from the sample snapshot on any machine:

```bash
python3 perf_latency_report.py audit sample/snapshot --out /tmp/out >/dev/null; sha256sum /tmp/out/* sample/out/*
sh crosscheck.sh sample/snapshot sample/out
```

## Sample result (Dec 9 to Dec 17, 2026, 1,243 ten-minute samples)

- CPU steal p95 0.20%, highest 0.31%. CPU busy p95 4.91%, busiest sample 13.86%, busiest day mean 3.84%.
- 1-minute load p95 0.24 on 2 vCPUs. Disk await p95 1.01 ms, highest 4.48 ms; disk %util p95 1.07%.
- Verdict: enough CPU and disk headroom. Overall WARN only because of the one-sample gap sysstat leaves at each daily file rollover (8 in 9 days).

## Note on v1.0.1

The first live run (v1.0.0) graded `runq-sz` and reported FAIL on a host that was 96% idle. sysstat records `runq-sz` as a single instant, taken while the collector itself and other timers start. v1.0.1 grades the 1-minute load average instead and shows `runq-sz` for information. A fixture and a mutant cover this case.

Written by a validator operator with Claude Code (AI-assisted).
