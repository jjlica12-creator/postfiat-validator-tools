# vhs-consistency

`vhs_rpc_consistency.py` checks the public Validator History Service (VHS) against a node's
public JSON-RPC and the published validator list, for every validator on the list. It only
reads: public HTTP GETs plus the `server_info`, `manifest`, `ledger` (header only) and
`ledger_entry` RPC methods, spaced 0.25 s apart. No admin methods, keys or config files.

| Check per listed validator | Compared with | Classes |
| --- | --- | --- |
| `unl` membership and JSON type | published list | OK / MISMATCH / MISSING |
| `signing_key`, `domain`, `revoked` | node `manifest` RPC (+ list manifest) | OK / MISMATCH / MISSING / NOT_COMPARABLE |
| `ledger_hash` at VHS `current_index` | node `ledger` RPC at that index | OK / MISMATCH / TIMING (> 20 ledgers behind) / NOT_COMPARABLE (outside node history) |
| `base_fee`, `reserve_base`, `reserve_inc` | node `server_info` validated ledger | OK / MISMATCH / MISSING |
| `agreement_1h/24h/30day` | internal: score = 1 - missed/total, missed ≤ total, total ≈ window / s-per-ledger | OK / MISMATCH |
| `server_version`, Negative UNL | no public RPC source for other nodes | NOT_COMPARABLE (NegativeUNL members are listed) |

Anything flagged in pass 1 is fetched again after `--recheck-delay` (60 s) and gets a `final`
class: CONFIRMED_MISMATCH, CONFIRMED_MISSING, TIMING, or the recheck class. A schema audit counts
the JSON types of every field across all VHS rows.

## Usage

```bash
python3 vhs_rpc_consistency.py self-test
python3 vhs_rpc_consistency.py run --rpc http://127.0.0.1:5005 --outdir vhs_audit
python3 vhs_rpc_consistency.py redact vhs_audit/raw_responses.jsonl raw_responses.redacted.jsonl
```

`run` writes `raw_responses.jsonl` (every response body unmodified, with UTC time, request,
HTTP status, latency and body sha256) and `comparison.json` (per-validator expected vs observed).
Outside the raw file, validators are named `v-<sha256(master key)[:10]>`. `redact` makes a
shareable copy: base58 and hex node keys become v-ids, long base64 blobs become their hash, and
`body_sha256` still refers to the unmodified body. Python 3.8+ standard library only.

## Sample run (testnet, 2026-12-11)

`bug_report.md` covers the one confirmed finding (`unl` is `"rpc"` for list members and `false`
for others) plus what matched. `sample/` has the redacted raw responses, `comparison.json`, the
run transcript, and an independent curl + jq cross-check (`crosscheck.sh` / `crosscheck.txt`).
In the sample files, the operator's own domain is shown as `<operator-domain>`.
