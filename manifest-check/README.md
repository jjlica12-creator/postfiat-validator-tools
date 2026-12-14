# manifest-check

Read-only check of a validator's **manifest** (master key, ephemeral signing key,
sequence, domain) across several RPC endpoints, for use before and after a signing-key
(validator token) rotation. Python 3 stdlib only.

| File | What it is |
| --- | --- |
| `manifest_rotation_check.py` | `check` asks each `--source` for `manifest` + `server_info`, decodes the raw manifest blob and confirms it matches the RPC `details`, then compares sources. `selftest` runs 13 offline fixture cases plus a key-leak test and a base58 round trip. |
| `run.sh` | Live run on a Docker host: local node + public RPC, plus the admin `server_info` (via `docker exec`, piped, nothing written in the container) to confirm `pubkey_validator`. |
| `mutants.sh` | Seven copies of the script, each with one check disabled; the self-test must fail on every one. |
| `key_rotation_runbook.md` | Tabletop runbook for rotating the token: preconditions, steps, propagation check, roll-forward. Paper only. |
| `sample/` | Redacted output of a live run (Dec 14, 2026, testnet). |

## Statuses
Per source: `OK`, `UNKNOWN_KEY` (node has no manifest for that master key), `RPC_ERROR`
(network/HTTP error or `status: error`), `INCONSISTENT` (blob and `details` disagree, or the
blob does not decode), `REVOKED` (sequence 0xFFFFFFFF).
Across sources: `SEQ_MISMATCH`, `EPHEMERAL_MISMATCH`, `DOMAIN_MISMATCH`.
Overall: `PASS` (exit 0), `WARN` (exit 1: mismatch or only one source), `FAIL` (exit 2), usage error 3.

## Limits
- Manifest **signatures are not verified** (ed25519/secp256k1 are not in the stdlib); the blob
  check covers field consistency only.
- Keys are always printed shortened (6 + 4 characters).

```
python3 manifest_rotation_check.py selftest
python3 manifest_rotation_check.py check --key <MASTER> \
  --source local=http://127.0.0.1:5005 --source public=https://rpc.testnet.postfiat.org
sudo ./run.sh <MASTER> postfiatd https://rpc.testnet.postfiat.org out.json
```
