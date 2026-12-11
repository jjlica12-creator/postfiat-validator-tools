# ledger-history

`ledger_history_check.py` is a read-only ledger-history integrity check for a Post Fiat
(rippled-family) node. Python 3.8+, standard library only.

1. **Ranges and gaps.** It parses `complete_ledgers` from `server_info` (local node and a
   public node) into inclusive ranges and lists every gap.
2. **Chain links.** It walks the last N validated ledgers of the local node (headers only,
   `transactions: false`) and checks that every `parent_hash` equals the previous ledger's
   `ledger_hash`. It also flags sequence jumps and any ledger not marked validated.
3. **Public cross-check.** It compares a deterministic, evenly spaced sample of those ledger
   hashes (both ends included) with a public RPC node. Each sample is `MATCH`, `MISMATCH`,
   `NOT_IN_PUBLIC_RANGE` or `UNAVAILABLE`, so missing data is never counted as a pass.

Exit code: `0` PASS, `1` FAIL (gap, broken link or mismatch), `2` INCOMPLETE (not fully checked).
Every response is saved to `raw_responses.jsonl`. `server_info` is reduced to state, build,
`complete_ledgers` and the validated ledger before saving, so node keys and host ids never reach
the output. `report.json` holds the summary. The tool only sends `server_info` and `ledger`,
one call at a time, with `--delay` seconds between calls (default 0.25 s).

```bash
python3 ledger_history_check.py self-test
python3 ledger_history_check.py run --local-url http://127.0.0.1:5005 \
    --public-url https://rpc.testnet.postfiat.org --ledgers 500 --samples 7 --delay 0.25 --retries 1
```

`--public-url ''` skips the cross-check, which is then reported as SKIPPED. `--retries N`
re-asks a failed ledger fetch, and each retry is listed in the report. See [runbook.md](runbook.md)
for what to do with a gap or mismatch.

## Sample run (testnet validator, Dec 11, 2026, v1.1.0)

```
ledger_history_check.py 1.1.0  started 2026-12-11T05:41:12Z  finished 2026-12-11T05:43:20Z
settings: ledgers=500 samples=7 request_delay_s=0.25 timeout_s=10 retries=1

[1] local complete_ledgers: 8803630-8804235  (state=full, build=1.0.9)
    ranges=[[8803630, 8804235]]  held=606 ledgers
    gaps: none
    validated seq 8804235 inside complete_ledgers: True
    public complete_ledgers: 8750054-8804235  gaps: none

[2] parent_hash chain window [8803736, 8804235]: fetched 500 ledgers, links checked 499/499, broken 0, seq jumps 0, not validated 0, fetch errors 0

[3] public cross-check: {'MATCH': 7}
    8803736   MATCH                local 27A4F32880381DEB…  public 27A4F32880381DEB…
    8803819   MATCH                local 2F9BCF908656D856…  public 2F9BCF908656D856…
    8803902   MATCH                local 351A15120D8B9B52…  public 351A15120D8B9B52…
    8803986   MATCH                local 49D35DA4A9FA4068…  public 49D35DA4A9FA4068…
    8804069   MATCH                local 5AABDBF57B67D233…  public 5AABDBF57B67D233…
    8804152   MATCH                local 3A97B43E477D2FBA…  public 3A97B43E477D2FBA…
    8804235   MATCH                local D10C22E679216E57…  public D10C22E679216E57…

rpc calls: local 501, public 8
VERDICT: PASS (exit 0)
```

The first run three minutes earlier (v1.0.0, no retries) got one `lgrNotFound` for ledger
8803675. That ledger was inside `complete_ledgers`, and it served normally when asked again
seconds later. The run reported INCOMPLETE (exit 2), not PASS, which is the intended
behaviour. v1.1.0 added `--retries` so these cases are retried and logged.

An independent `jq` check of `raw_responses.jsonl` ([`chain.jq`](chain.jq)) gives the same
result: 499 links, 499 intact, 0 broken.

```bash
jq -s -r -f chain.jq run/raw_responses.jsonl
```
