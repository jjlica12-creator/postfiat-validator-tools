# Findings

Written by `alertcat.py report` from `result.json`; every figure below is a field of that file.

- Snapshot taken: 2026-12-19T20:42:47Z
- Node build: 1.0.9, server state: proposing
- Rules: 21; firing 0, ok 21, unknown 0, disabled 0
- Sources the collector could not get: 0

| State | Severity | Alert | Observed | Fires when |
| --- | --- | --- | --- | --- |
| OK | critical | `agreement_1h_low` | 100.0 | `agreement_1h_pct is below 90 percent` |
| OK | warning | `agreement_24h_low` | 100.0 | `agreement_24h_pct is below 99 percent` |
| OK | critical | `amendment_blocked` | false | `amendment_blocked is true` |
| OK | warning | `disk_low` | 73.45 | `disk_free_pct is below 15 percent free` |
| OK | warning | `high_load_factor` | 1 | `load_factor is above 10 times the base cost` |
| OK | warning | `ledger_gap` | 1 | `ledger_ranges is not 1 ranges` |
| OK | critical | `ledger_stale` | 3 | `validated_age_s is above 20 seconds` |
| OK | warning | `low_peers` | 19 | `peers is below 5 peers` |
| OK | warning | `memory_low` | 47.16 | `mem_available_pct is below 10 percent available` |
| OK | critical | `no_validated_ledger` | true | `has_validated_ledger is false` |
| OK | critical | `not_proposing` | "proposing" | `server_state is not one of ["proposing"]` |
| OK | critical | `quorum_unreachable` | -8 | `quorum_excess is above 0 validators` |
| OK | info | `recent_restart` | 1391288 | `uptime_s is below 3600 seconds` |
| OK | warning | `recent_state_change` | 1391247.9 | `state_duration_s is below 900 seconds` |
| OK | warning | `slow_consensus` | 2 | `converge_time_s is above 6 seconds` |
| OK | warning | `swap_high` | 24.83 | `swap_used_pct is above 50 percent used` |
| OK | warning | `thin_quorum_margin` | 8 | `quorum_margin is below 3 validators` |
| OK | warning | `unl_expiry` | 488.81 | `unl_days_left is below 14 days` |
| OK | critical | `unl_not_active` | "active" | `unl_status is not "active"` |
| OK | critical | `unsupported_amendment_majority` | 0 | `unsupported_majority is above 0 amendments` |
| OK | critical | `validator_key_unset` | true | `validator_key_set is false` |
