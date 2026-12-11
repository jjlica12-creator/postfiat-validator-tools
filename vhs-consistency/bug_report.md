# VHS `/v1/network/validators`: `unl` field mixes string and boolean (testnet, Dec 11 2026)

## Summary

In `GET https://vhs.testnet.postfiat.org/v1/network/validators`, the `unl` field has two JSON
types in the same response. It is the string `"rpc"` for all 25 validators on the published
validator list and the boolean `false` for the other 33 rows. Membership is correct (the 25
`"rpc"` rows are exactly the 25 listed validators), but the type is not consistent. Clients that test
`unl === true`, decode into a typed boolean, or count `unl == true` see **zero** UNL validators;
clients that test truthiness see 25.

Every other field compared against public RPC and the published list matched for all 25 listed
validators (see "What matched").

## Observed (persistent across two passes ~68 s apart and an independent curl/jq check)

| Capture | UTC | `unl` types in response | body sha256 |
| --- | --- | --- | --- |
| pass 1 (record n=1) | 2026-12-11T05:13:57Z | string 25 (`"rpc"`), boolean 33 (`false`) | `76657a6bd1d6d456184720f0e51cf2c5b1de9d5353fac4ab4510b226e2f69a6d` |
| recheck (record n=31) | 2026-12-11T05:15:05Z | string 25, boolean 33 | `5ed27e84f728c9ed269bd7e9bece21609791a6557163e60dce481fbbd99ee075` |
| curl + jq (`sample/crosscheck.txt`) | 2026-12-11T05:15:39Z | `[{"type":"boolean","n":33},{"type":"string","n":25}]` | n/a |

Expected: a boolean (`"unl": true` for listed validators), matching the type used in the
non-UNL rows. If the source of the UNL status matters (`"rpc"`), a separate field such as
`"unl_source": "rpc"` would keep `unl` boolean.

## Reproduce

```bash
curl -s https://vhs.testnet.postfiat.org/v1/network/validators \
  | jq -c '[.validators[].unl | type] | group_by(.) | map({type: .[0], n: length})'
# [{"type":"boolean","n":33},{"type":"string","n":25}]

curl -s https://vhs.testnet.postfiat.org/v1/network/validators \
  | jq '[.validators[] | select(.unl == true)] | length'
# 0   (but 25 validators are on the list)

curl -s https://postfiat.org/testnet_vl.json | jq -r '.blobs_v2[0].blob // .blob' \
  | base64 -d | jq -c '{sequence, n: (.validators|length)}'
# {"sequence":33,"n":25}
```

## Smaller schema notes (non-UNL rows, informational)

- `domain` is `null` in 2 of 58 rows; in those rows `domain_verified` is also `null` (consistent).
- One row has a non-null `domain` but `domain_verified: null`, while the other 55 rows use
  `true`/`false`. Worth a decision: `false` (not verified yet) or documented tri-state.
- Version spread across all 58 rows: 1.0.9 ×54, 1.0.0 ×2, 1.0.8 ×1, 1.0.4 ×1 (all 25 listed
  validators report 1.0.9).

## What matched (25/25 listed validators, both passes)

| Check | Source of truth | Result |
| --- | --- | --- |
| UNL membership (truthy `unl`) | published list, sequence 33 | 25/25 OK; no VHS row marks a non-listed validator as UNL |
| `signing_key` | node `manifest` RPC (`ephemeral_key`) | 25/25 OK; list manifests carry the same keys |
| `domain` | node `manifest` RPC | 25/25 OK |
| `revoked` | manifest sequence ≠ 0xFFFFFFFF | 25/25 OK |
| `ledger_hash` at `current_index` | node `ledger` RPC at that index | 25/25 OK. VHS `current_index` was 0–1 ledgers behind the node in an earlier run (05:11:48Z, v1.0.0; data not included here) and 20 ledgers (~61 s) behind in run 2 (05:13:57Z), which fits a refresh interval of about a minute |
| `base_fee` / `reserve_base` / `reserve_inc` | node `server_info` validated ledger | 25/25 OK (10 / 10,000,000 / 2,000,000 drops) |
| `agreement_1h/24h/30day` internal consistency | `score == 1 - missed/total` (5 dp), `missed ≤ total`, `total` within ±20% of ledgers expected at 3.03 s/ledger | 75/75 OK |

## Final coverage (25 listed validators)

| Field | OK | MISMATCH | MISSING | NOT_COMPARABLE |
| --- | --- | --- | --- | --- |
| `unl` membership | 25 | 0 | 0 | 0 |
| `unl` JSON type (boolean) | 0 | **25** (confirmed on recheck) | 0 | 0 |
| `signing_key` | 25 | 0 | 0 | 0 |
| `domain` | 25 | 0 | 0 | 0 |
| `revoked` | 25 | 0 | 0 | 0 |
| `ledger_hash` at `current_index` | 25 | 0 | 0 | 0 |
| `base_fee` / `reserve_base` / `reserve_inc` | 25 each | 0 | 0 | 0 |
| `agreement_1h` / `24h` / `30day` arithmetic | 25 each | 0 | 0 | 0 |
| `server_version` | 1 (operator's own validator, self-check below) | 0 | 0 | 24 (no public source for remote nodes) |

### server_version self-check (operator's own validator, 2026-12-11T05:30:30Z)

The script cannot tell which listed validator belongs to the operator (that needs the admin
`pubkey_validator` or an operator-supplied key), so this check was run by hand for that one row
(`v-7b50688be6`):

```
$ K=<own master key>; V=$(curl -s https://vhs.testnet.postfiat.org/v1/network/validators | jq -r --arg k $K ".validators[] | select(.master_key==\$k) | .server_version"); N=$(curl -s 127.0.0.1:5005 -d {"method":"server_info"} | jq -r .result.info.build_version); echo vhs=$V node=$N $([ "$V" = "$N" ] && echo MATCH || echo NO-MATCH)
vhs=1.0.9 node=1.0.9 MATCH
record n=1 2026-12-11T05:13:57Z vhs_server_version=1.0.9
record n=31 2026-12-11T05:15:05Z vhs_server_version=1.0.9
record n=3 2026-12-11T05:13:57Z node_build_version=1.0.9
record n=32 2026-12-11T05:15:05Z node_build_version=1.0.9
```

The `record n=` lines come from `raw_responses.jsonl` of the published run, where the VHS row and
the node's `server_info` were captured in the same pass.

## Not comparable / limitations

- `server_version` of other validators: public RPC only exposes the queried node's own
  `build_version`, so VHS versions could not be checked against an independent source.
- Negative UNL: the validated ledger has no `NegativeUNL` object (`ledger_entry` →
  `entryNotFound`), so nothing was disabled. VHS has no field for it.
- Agreement numbers can only be checked for internal consistency; there is no public RPC source
  for another validator's missed-ledger count.
- One node's view (a testnet validator on 1.0.9), two snapshots ~68 s apart. Validators not on
  the published list were included only in the schema/type audit.

## Data

Tool: `vhs_rpc_consistency.py` v1.0.1 (this folder; Python standard library only).
`sample/raw_responses.redacted.jsonl` has all 59 responses with time, request, status, latency,
and `body_sha256` of the **unmodified** body. Node public keys are replaced by
`v-<sha256(key)[:10]>`, long base64 blobs by their hash, and the operator's own domain by
`<operator-domain>`. `sample/comparison.json` has per-validator expected vs observed values.
