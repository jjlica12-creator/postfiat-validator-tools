# Validator error-budget policy and burn-rate runbook (one page)

**SLO:** 99.9 % validation agreement over a rolling 30 days, as published by the public VHS
(`agreement_30day`). **Error budget:** 0.1 % of ledgers in the window, about 855 missed
ledgers at ~28,500 ledgers/day (≈ 43 minutes of not validating). **Burn rate** = (missed /
total in a window) ÷ 0.001; a burn rate of 1 spends exactly the 30-day budget in 30 days.
Measure with `validator_slo.py report` (exit 1 = an alert below fired). Every step here is
read-only unless the step says "operator decision".

| Level | Trigger (any) | Meaning | Response |
|---|---|---|---|
| **PAGE-fast** | 1h burn ≥ 14.4 | ≈ 2 % of the monthly budget gone in 1 h; ≥ 18 of ~1,200 ledgers missed | Within 15 min: run triage (below). If the node is not `proposing`, follow the sync-loss playbook. Post a short status note. |
| **PAGE-slow** | 6h burn ≥ 6 | 5 % of the budget in 6 h | Same as above within 1 h. *Note: VHS has no 6h aggregate; the tool reports 6h as INSUFFICIENT_DATA. Until a 6h source exists, use two consecutive 1h readings ≥ 6 as the stand-in and say so.* |
| **TICKET** | 24h burn ≥ 3 | 10 % of the budget in a day | Open a ticket the same day: find the cause from logs + `state_accounting` transitions; no change to the node without a written plan. |
| **FREEZE** | 30d budget used ≥ 100 % | The 99.9 % SLO is currently missed | No planned restarts, upgrades or config changes until the budget is positive again, except security fixes or network-mandated upgrades (operator decision, announced first). Check the date each bad day leaves the window (`report.md` lists them). |
| **WATCH** | 30d budget used ≥ 75 % | Little margin left | Schedule any maintenance in a single short window; prepare it so downtime is minutes, not hours. |
| OK | none of the above | | Normal operations; maintenance allowed. |

**Triage (read-only, ≤ 5 min)**
1. `docker exec <container> curl -s localhost:5005 -d '{"method":"server_info"}'` → `server_state`,
   `server_state_duration_us` (how long in this state), `validated_ledger.age` (> 10 s is stale),
   `peers` (< 10 is low), `load_factor` (> 1 under load), `state_accounting.*.transitions` (rising = flapping).
2. Public view: VHS `/v1/network/validator/<key>` `agreement_1h`, and the public RPC's validated ledger
   index vs yours (lag > 2 ledgers = behind).
3. Host: `uptime` (load), `df -h` (disk), `docker inspect -f '{{.State.StartedAt}} {{.RestartCount}}'`
   (unexpected restart?), `journalctl -k --since -1h | grep -i oom` (memory kill?).
4. Log: count `ERR|FTL` lines in the last hour of the node log; compare with the error catalogue.

**What spends the budget (seen on one testnet validator, 30 days to 2026-12-10)**

| Day | Missed | Cause (operator log) |
|---|---|---|
| 2026-11-27 | 857 | host migration (~45 min not validating) |
| 2026-12-03 | 21 | container (re)start at 18:14 UTC (~1 min resync) |
| 2026-11-15, 11-22 | 16, 14 | weekly forced container recreate on the old host |
| 2026-12-08 | 1 | single missed ledger (cause not identified) |

Lessons: one host migration used the whole monthly budget; a planned restart costs ~15–25
ledgers. **Budget each maintenance:** expected missed ledgers = downtime seconds ÷ ~3.03 s/ledger
+ ~20 for resync; do it only if the result stays under the remaining budget.

**Limits:** VHS agreement can lag the node by up to ~1 min; daily (UTC-day) report totals differ
from the rolling 24h/30d totals, so compare like with like. Freshness sampling at 60 s cannot see
gaps shorter than a minute (resolution = 1/samples).
