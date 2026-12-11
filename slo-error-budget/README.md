# slo-error-budget

Read-only availability SLIs, a 30-day error budget and 1h/6h/24h burn rates for a Post Fiat
validator. Python 3 standard library only; the cross-check uses curl, jq and awk.

| File | What it is |
| --- | --- |
| `validator_slo.py` | `collect` captures `server_info` (start/end), the public VHS validator record and daily reports, and samples ledger freshness (state, validated-ledger age, lag vs a public RPC node) every N seconds. `report` turns `raw.json` into `report.json` + `report.md`. `selftest` checks the math and redaction offline. |
| `crosscheck.sh` | Recomputes the key figures from *different* sources: the VHS network list (not the per-validator endpoint), a jq sum of the UTC-day reports, the `server_state` RPC (not `server_info`) and the `ledger` RPC on both nodes. |
| `error_budget_runbook.md` | One-page policy: what to do at each burn-rate level (PAGE / TICKET / FREEZE / WATCH), read-only triage, and how to budget maintenance. |

## Usage

```bash
python3 validator_slo.py selftest
# admin RPC inside the container, read via `docker exec ... curl` (nothing written in the container)
sudo PF_VALIDATOR_KEY=<master public key> python3 validator_slo.py collect \
     --docker postfiatd --out run1 --minutes 60 --interval 60
python3 validator_slo.py report --raw run1/raw.json --out run1      # exit 1 = an alert level fired
PF_VALIDATOR_KEY=<master public key> ./crosscheck.sh
```

Options: `--rpc` (default `http://127.0.0.1:5005`, used directly when `--docker` is not given),
`--public-rpc`, `--vhs`, `--slo` (default 0.999), `--max-age` (validated ledger age, default 10 s),
`--max-lag` (ledgers behind the public node, default 2).

## How the numbers are computed

- **Agreement SLI** = 1 − missed/total from VHS `agreement_1h`, `agreement_24h`, `agreement_30day`.
  **Burn rate** = (missed/total) ÷ (1 − SLO). **Budget** = 30-day total × (1 − SLO) missed ledgers.
- **6h** is always `INSUFFICIENT_DATA`: VHS publishes no 6-hour aggregate and the tool does not
  extrapolate. Freshness windows longer than the sampled span are also `INSUFFICIENT_DATA`.
- **State SLI** = time in `full` ÷ all `state_accounting` time. There is no `proposing` bucket:
  a proposing validator's time is counted in `full`, and `server_info` already includes the
  running time of the current state (`full.duration_us == server_state_duration_us` while it has
  stayed proposing since start).
- The UTC-day reconstruction lists every day with misses and when it leaves the 30-day window,
  i.e. when that part of the budget comes back.

## Redaction

Public keys are shortened to first 6 + last 4 characters; `hostid`, `ports`, `domain`, `git`,
`validator_list` and `signing_key` fields are dropped before `raw.json` is written. No config,
env or key files are read.

## Sample

`sample/` holds a 60-minute testnet run from Dec 11, 2026 (raw input, report and cross-check
output). In that run the 30-day budget at 99.9 % was 106 % used, almost all of it by one host
migration on Nov 27 (857 missed ledgers), while the 1h and 24h burn rates were 0.
`raw.json` was collected by version 1.0.0; the report and transcript were produced by 1.0.2. Later
versions changed only `report` (UTC-day reports sorted by date) and the synthetic key in `selftest`;
the collect code is identical. The operator's shortened key in the sample files is masked as
`nXXXXX…XXXX` with `sed 's/<short key>/nXXXXX…XXXX/g'`, so the sample hashes differ from the originals.
