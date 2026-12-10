# postfiat-validator-tools

Read-only tools and notes for running a Post Fiat (rippled-family) validator, written while operating a testnet validator in Docker (`postfiatd`).

Every tool here only **reads**. None of them restarts the node, changes its config or touches keys, tokens or wallet seeds. Output redacts IP addresses, node keys and account IDs where they appear.

| Folder | What it does |
| --- | --- |
| [`log-triage/`](log-triage/) | `validator_log_triage.py` sorts ERR/WRN/FTL lines from `debug.log` into categories (peer, consensus, ledger, overlay, other), counts them per hour and checks alert thresholds. `error_catalogue.md` explains the common errors and which ones matter. |
| [`storage-audit/`](storage-audit/) | `validator_storage_audit.py` measures disk use, ledger retention (`online_delete`) and Docker log and image sizes, and projects headroom. `operator_note.md` contains the measured results and recommendations. |
| [`unl-domain-audit/`](unl-domain-audit/) | `unl_manifest_domain_audit.py` checks every UNL validator's manifest signatures, signing-key consistency (published list vs live RPC vs VHS) and domain attestation (`/.well-known/pft-ledger.toml`), and includes a `--self-test` with negative controls. `report.md` is a sample run from Dec 10, 2026. |
| [`peer-overlay-health/`](peer-overlay-health/) | `peer_overlay_health.py` samples the admin `peers` and `server_info` RPC and the public VHS topology, and reports peer count, inbound/outbound split, version spread, latency, churn and concentration proxies (/24, `server_domain`). Peer IPs and node keys are stored only as salted hashes. Includes `--self-test`. `runbook.md` is a low-peer / peer-churn runbook with alert thresholds and read-only diagnostic commands. |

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
