# Post Fiat testnet: UNL manifest and domain-verification audit (2026-12-10 01:31 UTC)

Tool: `unl_manifest_domain_audit.py` v1.0.0 (sha256 b1965f89…0503). Read-only, public data only:
the publisher list `https://postfiat.org/testnet_vl.json`, public RPC `manifest`
(`rpc.testnet.postfiat.org`), public VHS `/v1/network/validators`, and each domain's
`https://<domain>/.well-known/pft-ledger.toml`. Identifiers are hashed
(`v-` + sha256(master key)[:10]); domains are public by design and kept.
Raw output: `run/raw.json` (sha256 807ff7db…2220), written unmodified by the script.

## Coverage
- Published list: sequence 33, effective 2026-12-08 20:08:17 UTC, expires 2028-04-21.
- **25 of 25** listed validators audited; VHS also marks exactly 25 as UNL, same set
  (`listed_but_not_vhs_unl` 0, `vhs_unl_not_in_list` []). Same 25 as the Dec 8 census.
- Extra: the 33 validators VHS knows that are **not** on the list, reported separately.

## UNL results (25)
| Check | Result |
| --- | --- |
| Manifest signatures, list copy (master + signing) | 25/25 valid |
| Manifest signatures, live RPC copy | 25/25 valid |
| Key types | master 25 ed25519, signing 25 secp256k1 (both verify paths exercised) |
| Signing key: list = live RPC = VHS | 25/25 consistent |
| Domain declared in manifest | 25/25 |
| TOML attestation over HTTPS | **25/25 VERIFIED** (all via `pft-ledger.toml`) |
| Our verdict vs VHS `domain_verified` | 0 disagreements |

Manifest sequence (= rotation evidence): 8 validators at seq 1 (no re-issue ever);
17 at seq 2–13 (seq 2: 4, 3: 1, 4: 2, 5: 4, 6: 2, 7: 3, 13: 1), re-issued before the current list. Live seq = list seq for
all 25, so **no rotation since the list was published** (Dec 8 20:08 UTC).
Limit: earlier signing keys are not publicly observable, and a sequence bump can come from a key
rotation *or* a domain change — the tool reports "re-issued", not "rotated N times".
Run it again with `--previous run/raw.json` to detect future rotations exactly.

## Not on the list (33, VHS only) — notable failures
27 VERIFIED, 2 declare no domain, 4 fail:

| id | domain | result | reason | independent curl |
| --- | --- | --- | --- | --- |
| v-e8e0db18f9 | asename.space | FAILED | TIMEOUT | curl (28) timeout 10 s; DNS resolves |
| v-d59dd160a9 | pleasegivemetheairdrop.xyz | FAILED | TIMEOUT | curl (28) timeout 10 s; DNS resolves |
| v-bf0e4bcd5c | pf-ten1.ligaya.online | FAILED | HTTP_502 | http=502 |
| v-ad885b3324 | don.ravle.com | FAILED | TLS_FAIL: TLSV1_UNRECOGNIZED_NAME | curl (35) tlsv1 unrecognized name (no cert/SNI for this name) |
| v-c588d12635, v-63d5f51535 | – | NO_DOMAIN | manifest declares no domain | – |

**VHS disagreements (2):** VHS still shows `domain_verified: true` for v-bf0e4bcd5c
(pf-ten1, now HTTP 502) and v-e8e0db18f9 (asename.space, now timing out). VHS appears to cache
the last good result; its flag can lag a broken TOML endpoint. Neither is on the UNL.
For don.ravle.com VHS reports `null` (unknown), not false.

## How an operator fixes each failure
- TIMEOUT / HTTP_5xx: the web server for the domain is down — serve
  `/.well-known/pft-ledger.toml` over HTTPS again (static file is enough).
- TLS_FAIL unrecognized name: the HTTPS server has no certificate/vhost for that exact name —
  add the name to the certificate and server config.
- KEY_NOT_LISTED / NO_ATTESTATION / BAD_ATTESTATION_SIGNATURE (none seen today): the TOML's
  `[[VALIDATORS]]` entry must have `public_key` = master key and `attestation` = master-key
  signature over `[domain-attestation-blob:<domain>:<master key>]`.
- NO_DOMAIN: set a domain in the manifest (validator-keys `set_domain`), publish the new
  manifest/token, then serve the TOML.

## Checks that the checker can fail
`--self-test` PASS 6/6: a 1-bit flip in the manifest signature is rejected; an attestation is
rejected against the wrong domain and when 1 hex digit is changed; an unresolvable domain gives
DNS_FAIL. Independent of the script's code, `openssl pkeyutl -verify` confirmed app.w.ai's
attestation (exit 0) and rejected it for a wrong domain (exit 1).

## Safety
No restarts, no config changes: `docker inspect` (StartedAt, RestartCount, NanoCpus, Memory,
Image) before = after, `diff` exit 0; `postfiatd.cfg` sha256 before = after (content not read),
`diff` exit 0. The script never contacts the local node and reads no keys or secrets.

Work done by Claude Code (AI agent) under the validator operator's direction.
