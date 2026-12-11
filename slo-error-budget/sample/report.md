# Validator SLO report (nXXXXX…XXXX)

Generated 2026-12-11T20:44:21+00:00 by validator_slo.py 1.0.2. Raw window 2026-12-11T19:43:27+00:00 .. 2026-12-11T20:42:28+00:00. SLO = 99.9% agreement, 30 days.

## Agreement (public VHS) and burn rates

| window | status | missed | total | SLI | burn rate | source |
|---|---|---|---|---|---|---|
| 1h | OK | 0 | 1187 | 1.0 | 0.0 | VHS agreement_1h (rolling) |
| 6h | INSUFFICIENT_DATA | - | - | - | - | none - VHS publishes 1h, 24h, 30d and UTC-day aggregates only; a 6h figure would need extrapolation, which this tool refuses |
| 24h | OK | 0 | 28553 | 1.0 | 0.0 | VHS agreement_24h (rolling) |
| 30d | OK | 909 | 855246 | 0.998937 | 1.063 | VHS agreement_30day (rolling) |

**30-day error budget:** allowed 855.2 missed ledgers, used 909 (106.3%), remaining -53.8, exhausted=True.

UTC-day reconstruction (30 days 2026-11-11..2026-12-10): missed 909 of 820739, SLI 0.998892 (UTC-day buckets; differs from the rolling 30d by the partial days at each end).
Days with misses (budget comes back as each leaves the window, if no new misses): 2026-11-15 missed 16 -> leaves 2026-12-15, 2026-11-22 missed 14 -> leaves 2026-12-22, 2026-11-27 missed 857 -> leaves 2026-12-27, 2026-12-03 missed 21 -> leaves 2027-01-02, 2026-12-08 missed 1 -> leaves 2027-01-07.

## Server state (server_info.state_accounting)

- sampling window: 3541.1 s of 3541.1 s in full/proposing -> SLI 1.0
- since process start: SLI 0.999944 over 700069.6 s (uptime 700070 s); state at end: proposing
- state_accounting has no 'proposing' bucket: proposing time is counted in 'full'

## Ledger freshness samples

60 samples every 60 s over 3540 s; good = state proposing/full, validated age <= 10 s, lag vs public RPC <= 2 ledgers. Good 60, bad 0, SLI 1.0 (resolution 0.0167); lag range -1..0.

- freshness 1h: OK, burn 0.0
- freshness 6h: INSUFFICIENT_DATA (samples cover 0.98 h < 6 h)
- freshness 24h: INSUFFICIENT_DATA (samples cover 0.98 h < 24 h)

## Alerts

- FREEZE: 30-day error budget exhausted
