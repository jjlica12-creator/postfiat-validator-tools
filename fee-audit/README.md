# fee-audit

Read-only audit of the fee and reserve settings a postfiatd (rippled-family) node works with,
compared between your own node and a public RPC endpoint.

It answers four questions an operator otherwise checks by hand:

1. What are the network's base fee, account reserve and owner reserve right now, and are they
   what I expect?
2. Do my node and a public node hold the same settings at about the same ledger?
3. Is my node (or the public one) asking for more than the base fee because of load,
   a full open ledger or a filling transaction queue?
4. Do the different RPC calls of one node agree with each other?

## What it sends

Only these four JSON-RPC methods, all read-only: `server_info`, `server_state`, `fee`, and
`ledger_entry` for the single `FeeSettings` object in the validated ledger. The tool refuses to
build a request for any other method. It sends no transactions and changes nothing on the node.

## Use

```
# 1. collect: one snapshot file with the fee-related fields of both endpoints
python3 fee_audit.py collect --out snapshot.json \
  --local-exec "sudo docker exec -i postfiatd curl -s -m 10 localhost:5005 -d @-" \
  --public-url https://rpc.testnet.postfiat.org

# 2. build: grade the snapshot offline, write result.json, print the report
python3 fee_audit.py build --snapshot snapshot.json --config expected.json --out result.json
```

`--local-exec` is any command that reads one JSON-RPC request on stdin and prints the reply
(use `--local-url http://localhost:5005` instead if the admin port is reachable as a URL).
`--out` is always a file. `build` needs no network, so a snapshot can be graded again anywhere:

```
python3 fee_audit.py build --snapshot sample/run/snapshot.json --config expected.json --out /tmp/r.json
cmp /tmp/r.json sample/run/result.json      # same bytes (checked on Python 3.12 and 3.13)
```

Exit code of `build`: 0 PASS, 1 WARN, 2 FAIL, 3 UNKNOWN. The worst check decides; FAIL outranks
UNKNOWN. Missing or unreadable data is UNKNOWN, never PASS.

## Checks

Each source (`local`, `public`) gets the same twelve checks, then five compare the two views.

| Check | Grade rule |
| --- | --- |
| `<src>.rpc` | UNKNOWN if any of the four calls gave no usable answer (the failed ones are listed) |
| `<src>.server_state` | WARN if the node is not `proposing` / `validating` / `full` |
| `<src>.validated_age` | WARN above 20 s, FAIL above 120 s |
| `<src>.fee_settings` | UNKNOWN if the FeeSettings object is unreadable, WARN if its ledger is not validated |
| `<src>.base_fee`, `.reserve_base`, `.reserve_inc` | FAIL if the FeeSettings value differs from `expected.json` |
| `<src>.consistency` | 7 comparisons of `server_state`, `server_info` (XRP-style units x 1e6) and `fee` against FeeSettings. A difference is FAIL at the same ledger, WARN at different ledgers; fewer than 7 possible is UNKNOWN |
| `<src>.load` | `load_factor / load_base`: WARN above 1, FAIL above 1000 |
| `<src>.open_ledger_fee` | `open_ledger_level / reference_level`: WARN above 1, FAIL above 1000 |
| `<src>.queue` | queue fill: WARN above 10 %, FAIL above 90 % |
| `<src>.network_id` | FAIL if not the expected network (left out when `network_id` is null) |
| `views.seq_gap` | distance between the two validated ledgers: WARN above 5, FAIL above 100 |
| `views.settings_agree` | different settings: FAIL when the views are within 5 ledgers, WARN when further apart |
| `views.network_id` | FAIL if the two endpoints are on different networks |
| `views.build_version` | WARN if the software versions differ |
| `views.open_fee_agree` | WARN if only one of the two sees an escalated open-ledger fee |

All limits and expected values live in `expected.json`. A misspelled key or a non-numeric
expected value is rejected instead of being ignored.

## result.json

Every number in the printed report is a field: `views.local.*` and `views.public.*` hold the
raw and derived values (`fs_base_fee_drops`, `load_ratio`, `open_fee_multiple`,
`queue_fill_pct`, ...), and each entry of `checks` has `id`, `status`, `observed`, `expected`
and a one-line `detail`. `config` records the limits used, `counts` and `overall` the outcome.

## What the snapshot keeps

Collection keeps a fixed whitelist of fee-related fields and drops everything else at once:
node and validator public keys, host id, ports, peers. Transport errors are recorded by error
class only, because error messages can contain addresses. The snapshot holds ledger sequence
numbers and ledger hashes (public data) and the public endpoint's URL.

## Tests

| File | What it shows |
| --- | --- |
| `selftest.py` | 48 fixtures (a healthy snapshot with one thing changed each, including every limit at and just above its value) and 32 unit checks: 181 assertions. Output: `selftest_output.txt` |
| `mutants.py` | 36 single-line changes to the tool; each must make the self-test fail on a named assertion. Output: `mutants_output.txt` |
| `crosscheck.sh` | No Python: recomputes the derived numbers from the snapshot with `jq`, then reads the settings again with `curl` + `jq` and compares them with `result.json`. It expects a snapshot in which both endpoints answered |
| `run_live.sh` | One echoed read-only run on a validator host, with the container's start time and restart count before and after |

## Sample

`sample/run/` is a real run on a Post Fiat testnet validator (2026-12-18): `snapshot.json` as
collected, `result.json`, and the transcripts. `sample/transcript-run1.txt` is the first run,
in which `crosscheck.sh` reported six false mismatches because it compared `1` with `1.0` as
text; the tool's grades were right. The script now compares numbers as numbers, and
`sample/transcript-run2.txt` is the run after that fix. `sample/FINDINGS.md` has the result in
plain words. `sample/example-unhealthy/` is a self-test fixture (not a real node) that shows
what WARN, FAIL and UNKNOWN look like; `python3 selftest.py --write-example DIR` rebuilds it.

See `RUNBOOK.md` for what to do with each non-PASS grade. `SHA256SUMS` lists every file.
