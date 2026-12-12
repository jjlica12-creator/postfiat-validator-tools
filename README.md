# postfiat-validator-tools

Read-only tools and notes for running a Post Fiat (rippled-family) validator, written while operating a testnet validator in Docker (`postfiatd`).

Every tool here only **reads**. None of them restarts the node, changes its config or touches keys, tokens or wallet seeds. Output redacts IP addresses, node keys and account IDs where they appear.

| Folder | What it does |
| --- | --- |
| [`log-triage/`](log-triage/) | `validator_log_triage.py` sorts ERR/WRN/FTL lines from `debug.log` into categories (peer, consensus, ledger, overlay, other), counts them per hour and checks alert thresholds. `error_catalogue.md` explains the common errors and which ones matter. |
| [`storage-audit/`](storage-audit/) | `validator_storage_audit.py` measures disk use, ledger retention (`online_delete`) and Docker log and image sizes, and projects headroom. `operator_note.md` contains the measured results and recommendations. |
| [`unl-domain-audit/`](unl-domain-audit/) | `unl_manifest_domain_audit.py` checks every UNL validator's manifest signatures, signing-key consistency (published list vs live RPC vs VHS) and domain attestation (`/.well-known/pft-ledger.toml`), and includes a `--self-test` with negative controls. `report.md` is a sample run from Dec 10, 2026. |
| [`peer-overlay-health/`](peer-overlay-health/) | `peer_overlay_health.py` samples the admin `peers` and `server_info` RPC and the public VHS topology, and reports peer count, inbound/outbound split, version spread, latency, churn and concentration proxies (/24, `server_domain`). Peer IPs and node keys are stored only as salted hashes. Includes `--self-test`. `runbook.md` is a low-peer / peer-churn runbook with alert thresholds and read-only diagnostic commands. |
| [`prometheus-exporter/`](prometheus-exporter/) | `postfiat_metrics.py` is a one-shot Prometheus exporter (stdout or atomic textfile-collector file). It covers server state, peers, validated ledger age, load factor, fee levels and transaction queue, consensus proposers vs quorum, validator-list expiry and public VHS agreement. Each metric has an explicit availability series. `postfiat_alerts.yml` holds 23 warning/critical rules. The script's `--self-test` and `--backtest` check the rules offline against saved scrapes. |
| [`dr-inventory/`](dr-inventory/) | `validator_dr_inventory.py` builds a read-only disaster-recovery inventory: container, image digest, Compose and run parameters, config/data/log paths with sizes, ports, systemd units, cron and ops scripts. Non-secret files get SHA-256; secret files (e.g. `postfiatd.cfg` with the validator token) are never opened, only presence and permissions. Outputs an ordered back-up / recreate plan and includes `--self-test` with a canary secret. `README.md` has a rebuild checklist template. |
| [`network-load/`](network-load/) | `network_load_report.py` samples the public `server_info`, `fee` and `ledger` RPC at a low rate. It reports seconds per ledger, transactions per ledger and type mix, headroom before open-ledger fee escalation, the transaction queue and load factor, and evaluates 8 alert rules. Includes a `self-test` subcommand with quiet, congested and gapped synthetic data. |
| [`vhs-consistency/`](vhs-consistency/) | `vhs_rpc_consistency.py` checks the public Validator History Service against a node's public RPC and the published validator list for every listed validator: membership and type of `unl`, signing key, domain, revocation, ledger hash at the reported index, fees/reserves, and agreement-score arithmetic. It rechecks anything flagged, keeps every raw response with a hash, and includes `self-test` and `redact` subcommands. `bug_report.md` covers a Dec 11, 2026 testnet run (`unl` returns `"rpc"` instead of `true`). |
| [`ledger-history/`](ledger-history/) | `ledger_history_check.py` parses `complete_ledgers` into ranges and reports gaps, checks the `parent_hash` chain over the last N validated ledgers (rate-limited, headers only), and compares a deterministic sample of ledger hashes with a public RPC node (`MATCH` / `MISMATCH` / `NOT_IN_PUBLIC_RANGE` / `UNAVAILABLE`). Retries are logged. Includes a `self-test` subcommand and `chain.jq` for an independent check of the raw output. `runbook.md` covers confirming, preserving evidence for and escalating a gap or hash mismatch (paper only). `sample/` holds an unmodified Dec 11, 2026 testnet run. |
| [`slo-error-budget/`](slo-error-budget/) | `validator_slo.py` computes availability SLIs (public VHS agreement 1h/24h/30d, `state_accounting` time in `full`, sampled ledger freshness vs a public node), a 30-day error budget and 1h/6h/24h burn rates; windows it cannot cover are reported as `INSUFFICIENT_DATA`, never extrapolated. Subcommands `collect`, `report`, `selftest`. `crosscheck.sh` recomputes the key figures from other endpoints with curl + jq + awk. `error_budget_runbook.md` is a one-page burn-rate response policy. `sample/` holds a 60-minute Dec 11, 2026 testnet run. |
| [`timer-watch/`](timer-watch/) | `timer_watch_audit.py` checks the monitoring jobs themselves. For every systemd timer with a given prefix it reports schedule, last run and exit result, run and failure counts, success and failure streaks and the longest gap against the expected interval, with a verdict (`OK` / `STALE` / `FAILING` / `DISABLED` / `NEVER_RUN` / `INSUFFICIENT_DATA`). It reads only systemd's own lifecycle records, never job output. Subcommands `audit` and `selftest`. `crosscheck.sh` recomputes the figures with plain journalctl, grep and awk. `coverage.md` maps validator failure modes to the jobs that would catch them, `offline_blindspot_test.sh` tests a healthcheck script against stubbed faults, and `runbook.md` covers a silent monitoring failure (paper only). `sample/` holds a Dec 12, 2026 testnet run. |
| [`unl-round-verify/`](unl-round-verify/) | `unl_round_verify.py` checks published Dynamic UNL scoring rounds from public data only. It recomputes diversity and final scores, replays the seat selection (cutoff, seat cap, minimum gap), checks file hashes and the signed list's contents, and reports `MATCH` / `MISMATCH` / `NOT_CHECKABLE` per round with the reason, plus entries, exits, margins and how many points each validator is from gaining or losing its seat. Subcommands `fetch`, `verify`, `id`, `selftest`. `crosscheck.sh` recomputes the key figures with curl, jq and sha256sum. `runbook.md` covers a validator near the cutoff or off the list (paper only). `sample/` holds a Dec 12, 2026 testnet run over 34 rounds. |

## Usage

Python 3.8+ and the standard library only, unless a script's header says otherwise. Each script's docstring lists its flags and environment variables. Run any of them with `--help`.

```bash
python3 log-triage/validator_log_triage.py --logs '/opt/postfiatd/logs/debug.log*' --hours 24
python3 unl-domain-audit/unl_manifest_domain_audit.py --self-test
```

## Notes

- Built by a validator operator with Claude Code (AI-assisted). Review a script before running it on your own host.
- Issues and fixes are welcome.

License: MIT
