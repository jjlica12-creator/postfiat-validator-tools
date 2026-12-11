# network-load

`network_load_report.py` samples a node's public JSON-RPC (`server_info`, `fee`, `ledger`)
at a low rate and reports network load, how much room is left before open-ledger fee
escalation starts, and which alert rules would have fired. It only reads: no transactions,
no admin methods, no config, keys or env files.

## Modes

| Mode | What it does |
| --- | --- |
| `sample` | Polls `fee` + `server_info` every `--interval` s for `--duration` s and fetches every validated ledger in the window (`ledger` with `transactions`/`expand`). Writes one compact raw JSON file (per-ledger: index, full hash, close time, resolution, tx count, tx types, tx results, fees; per-sample: ledger size vs expected size, queue, open-ledger fee level, load factor, server state, validated seq). No account IDs are stored. |
| `report` | Reads a raw file and writes a Markdown report: seconds per ledger, tx per ledger, tx type mix, fee-escalation headroom, queue, fee multiplier, and the alert table. `--json` also prints the analysis. |
| `self-test` | Runs the analysis on synthetic quiet, congested and gapped data and checks that every rule fires when it should and stays quiet otherwise. No node needed. |

## Usage

```bash
python3 network_load_report.py self-test
python3 network_load_report.py sample --rpc-url http://127.0.0.1:5005 \
    --duration 1800 --interval 30 --out raw.json
python3 network_load_report.py report raw.json --out report.md
```

Python 3.8+ standard library only. A 30-minute run at 30 s makes about 720 RPC calls
(2 per sample plus 1 per ledger), and `--max-catchup` bounds the ledgers fetched per sample.
A 30-minute run on the quiet testnet in Dec 2026 gave 586 ledgers and a 117 KB raw file (32 KB gzipped).

## Alert rules (defaults, all overridable on the `report` command line)

| Rule | Severity | Fires when |
| --- | --- | --- |
| `LedgerFillHigh` | warn | 3+ consecutive ledgers hold >= 80% of `expected_ledger_size` |
| `TxQueueSustained` | warn | queue >= 1 in 3+ consecutive samples |
| `TxQueueNearFull` | crit | queue >= 50% of `max_queue_size` in any sample |
| `OpenLedgerFeeEscalated` | warn | `open_ledger_level / reference_level` >= 2 in 3+ consecutive samples |
| `LedgerCloseSlow` | warn | p95 wall-clock seconds per ledger (between samples) > 6 |
| `LedgerCloseStalled` | crit | a gap between consecutive ledgers' `close_time` > 30 s |
| `LocalLoadFactorHigh` | warn | `load_factor` >= 2 in 3+ consecutive samples |
| `LedgerGap` | crit | a ledger in the sampled range could not be fetched |

## Notes

- `close_time` is rounded to `close_time_resolution` (10 s on the testnet in Dec 2026), so
  single gaps between ledgers are coarse (e.g. 1 s then 8 s). The ledger rate is measured
  from wall-clock time between samples, and close-time gaps are used only for stall detection.
- The open-ledger fee rises once a ledger holds more than `expected_ledger_size`
  transactions. Headroom = `expected_ledger_size` minus the busiest ledger seen.
- A non-admin RPC port reports `server_state` as `full` even on a proposing validator.
  Use the admin port if you need `proposing`.
- Nodes with a small `online_delete` keep only a few hundred ledgers, so run `report`
  checks against ledgers soon after sampling.
