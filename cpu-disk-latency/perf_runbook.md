# Runbook: CPU steal and disk latency on a validator host

For a Post Fiat validator on a small burstable cloud instance. Everything here only reads.

## Run it (about 30 seconds, no root needed)

```bash
sh collect.sh run/snapshot                      # sadf text from /var/log/sysstat
python3 perf_latency_report.py audit run/snapshot --out run/out --baseline-pct 20
sh crosscheck.sh run/snapshot run/out           # awk + jq recheck of the worst intervals
```

`--baseline-pct` is your plan's all-day CPU allowance as a percent of all vCPUs (your provider's instance page or burst-capacity graph shows it). Leave it out if the instance is not burstable.

## What the numbers mean

| Check | Reads | WARN | FAIL | Why it matters for a validator |
| --- | --- | --- | --- | --- |
| C01 history | sample times | any gap or restart marker | under 50% of samples: UNKNOWN | no data is never "fine" |
| C02 steal | `%steal` | p95 ≥ 2%, or one sample ≥ 10% | p95 ≥ 10%, or a day's mean ≥ 5% | the hypervisor is giving your CPU time to someone else, or throttling you after burst credit ran out |
| C03 iowait | `%iowait` | p95 ≥ 5% | p95 ≥ 20% | CPUs idle because the disk is slow |
| C04 busy | `100 - %idle` | p95 ≥ 60%, or busiest day mean ≥ 70% of baseline | p95 ≥ 85%, or busiest day mean ≥ baseline | above baseline all day, burst credit drains and steal follows |
| C05 load | `ldavg-1` / CPUs | p95 ≥ 1.0 per CPU | p95 ≥ 2.0 per CPU | work is queueing for a CPU |
| C06 await | `await`, real disks | p95 ≥ 10 ms | p95 ≥ 50 ms | slow writes delay ledger persistence |
| C07 util | `%util`, real disks | p95 ≥ 50% | p95 ≥ 80% | the disk is close to saturated |

A missing file, column or value makes that check UNKNOWN. Exit code: 0 PASS, 1 WARN, 2 FAIL, 3 UNKNOWN.

## If steal is rising (C02 WARN or FAIL)

1. Look at the per-day table. Steal on one day only is usually a noisy neighbour: note it and re-run tomorrow.
2. Steal that climbs with your own CPU busy (C04) on a burstable plan means burst credit is spent. Check the provider's burst graph, and re-run with the right `--baseline-pct`.
3. Check the validator did not suffer: agreement for the same hours, `server_info` state and `load_factor`. Steal with normal agreement is a warning, not an incident.
4. Find what is using CPU before blaming the host: `top -b -n 1 | head -n 15` (read-only).

## If disk latency is rising (C06, C07 or C03)

1. Open `intervals.csv` and find the hours. Spikes at the same hour every day are a scheduled job (log rotation, backups, `online_delete`).
2. Compare `await` with `%util`. High await at low util points at the provider's storage; high await with high util is your own load.
3. Check free disk space and the node's `io_latency_ms` in `server_info`.

## When to resize or move (operator decision, planned as a maintenance window)

- C02 FAIL on 2 or more days in a week, or a day's mean steal ≥ 5%: move to a non-burstable or larger plan.
- C04 busiest day mean ≥ 70% of baseline for 3 days running: a larger plan before credit runs out.
- C05 p95 ≥ 1.0 per CPU for 3 days running: more vCPUs.
- C06 p95 ≥ 10 ms or C07 p95 ≥ 50% for 3 days running without a scheduled job explaining it: faster or provisioned-IOPS storage.
- Any single FAIL together with a drop in validation agreement in the same hours: treat as an incident and plan the move now.

Do not resize on one bad sample. A resize restarts the host and costs missed validations, so pick the window with the maintenance planner.

## Limits

- sysstat's default 10-minute samples are averages: a 20-second stall is invisible. Use `sar 1 60` by hand during an incident.
- With Debian/Ubuntu `debian-sa1`, the 23:50 to 00:00 UTC interval is not in the daily files, so C01 shows one gap per day.
- `runq-sz` is one instant per sample and is shown but not graded (on the test host it read 4 or more in 65 of 1,242 samples while the 1-minute load averaged 0.09).
- History length is whatever sysstat keeps (`HISTORY` in `/etc/sysstat/sysstat`, often 7 days).
