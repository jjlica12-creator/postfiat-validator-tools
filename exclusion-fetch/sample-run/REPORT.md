# Exclusion-list fetcher report

## Input

| Item | Value |
| --- | --- |
| File | `exclusion-lines.log (216 lines kept from debug.log-20261224-000001)` |
| SHA-256 of the bytes read | `c73abe983b6ba3e043114853d2be5fd060d3ea10df7eee0cc0c923a27844d976` |
| Lines read | 216 |
| Lines of partition `ValidatorExclusionManager` | 216 |
| Lines of other partitions | 0 |
| Lines that are not log entries | 0 |
| Log window start | 2026-12-23T15:00:03.824Z |
| Log window end | 2026-12-24T00:00:03.283Z |
| Fetch interval used | 300 s (from: default) |

## Fetch cycles

| Item | Count |
| --- | --- |
| Fetch cycles (attempts) | 108 |
| Ended with every source fetched and verified | 108 |
| Ended with only some sources | 0 |
| First fetch after start failed | 0 |
| No closing line (every source failed, or the node stopped mid-fetch) | 0 |
| No closing line before the end of the file | 0 |
| Per-source results: fetched and verified | 108 |
| Per-source results: failed | 0 |
| Cycles in which the combined list changed | 0 |

## Sources seen

| Source | Fetched and verified | Failed |
| --- | --- | --- |
| https://postfiat.org/exclusions.json | 108 | 0 |

## Gaps between fetch cycles

A gap is the time from the last line of one cycle to the last line of the next.
A gap above 1.5 intervals (450.000 s) counts as missed intervals.

| Item | Value |
| --- | --- |
| Gaps measured | 107 |
| Shortest gap | 299.759 s |
| Median gap | 300.001 s |
| Longest gap | 300.227 s |
| Gaps above the limit | 0 |
| Missed intervals in those gaps | 0 |
| Window start to first cycle | 275.879 s (missed intervals: 0) |
| Last cycle to window end | 23.388 s (missed intervals: 0) |

## Messages

Every message the source can write under this partition, with the level it has in the source. DBG and TRC lines appear only if the log level is raised.

| Message id | Level | Role | Lines |
| --- | --- | --- | --- |
| fetch_ok | NFO | ok | 108 |
| fetch_error | WRN | fail | 0 |
| bad_http_status | WRN | fail | 0 |
| read_error | WRN | fail | 0 |
| parse_or_verify_failed | ERR | fail | 0 |
| start_exception | ERR | fail | 0 |
| all_sources_ok | NFO | end_ok | 108 |
| partial_sources | WRN | end_partial | 0 |
| initial_fetch_failed | ERR | end_initial | 0 |
| json_parse_failed | ERR | detail | 0 |
| invalid_issuer | ERR | detail | 0 |
| parse_exception | ERR | detail | 0 |
| pubkey_mismatch | ERR | detail | 0 |
| pubkey_format | ERR | detail | 0 |
| unsupported_algorithm | ERR | detail | 0 |
| signature_exception | ERR | detail | 0 |
| ed25519_size | ERR | detail | 0 |
| ed25519_exception | ERR | detail | 0 |
| secp256k1_decode | ERR | detail | 0 |
| secp256k1_exception | ERR | detail | 0 |
| skipped_address | WRN | detail | 0 |
| list_changed | NFO | change | 0 |
| changed_not_marked | WRN | change | 0 |
| fetcher_initialized | NFO | info | 0 |
| fetcher_no_sources | NFO | info | 0 |
| fetcher_started | NFO | life | 0 |
| fetcher_stopped | NFO | life | 0 |
| dbg_already_fetching | DBG | info | 0 |
| dbg_fetching_all | DBG | info | 0 |
| dbg_starting_request | DBG | info | 0 |
| dbg_all_complete | DBG | info | 0 |
| dbg_list_unchanged | DBG | info | 0 |
| mgr_constructed | NFO | info | 0 |
| mgr_feature_off | NFO | info | 0 |
| mgr_account | NFO | info | 0 |
| mgr_initialized | NFO | info | 0 |
| mgr_fetcher_not_ready | NFO | info | 0 |
| mgr_sources_blocked | WRN | info | 0 |
| mgr_list_modified | NFO | info | 0 |
| mgr_pending | NFO | info | 0 |
| mgr_reasons | NFO | info | 0 |
| mgr_providing | NFO | info | 0 |
| mgr_no_account | WRN | info | 0 |
| mgr_no_ledger | WRN | info | 0 |
| dbg_mgr_not_ready | DBG | info | 0 |
| dbg_mgr_blocked | DBG | info | 0 |
| dbg_mgr_added | DBG | info | 0 |
| dbg_mgr_queued_add | DBG | info | 0 |
| dbg_mgr_queued_remove | DBG | info | 0 |
| dbg_mgr_no_account_root | DBG | info | 0 |
| dbg_mgr_read | DBG | info | 0 |
| trc_mgr_not_initialized | TRC | info | 0 |
| trc_mgr_rate_limited | TRC | info | 0 |
| trc_mgr_no_pending | TRC | info | 0 |

Lines by level as written in the log: NFO 216.

Failure messages with no line in this input: fetch_error, bad_http_status, read_error, parse_or_verify_failed, start_exception, json_parse_failed, invalid_issuer, parse_exception, pubkey_mismatch, pubkey_format, unsupported_algorithm, signature_exception, ed25519_size, ed25519_exception, secp256k1_decode, secp256k1_exception, skipped_address, partial_sources, initial_fetch_failed, changed_not_marked.

## Lines not recognised

Recognised: 216. Not recognised: 0. Recognised at a level other than the source's: 0.

## Run notes (written by hand)

**Input.** One rotated log of a Post Fiat testnet validator (postfiatd 1.0.9 in Docker, one
exclusion source configured, default info log level):
`/var/log/postfiatd/debug.log-20261224-000001` inside the container, 113,711,838 bytes,
469,218 lines, first line 2026-Dec-23 15:00:03.824923778 UTC, last line
2026-Dec-24 00:00:03.283662176 UTC (8 h 59 min 59.459 s).

SHA-256 of the whole log file: `9b5d767ef8e769ffd5a2bb73758b6f02a26a5c0af462901e8cc5c9b26712b2fa`

**How it was read.** Once, at 2026-12-24 01:29:06 UTC, with the command in `host-read.sh`
(`docker exec ... cat` piped through `sha256sum` and one `awk` on the host; nothing written on
the host). The `awk` kept every line containing "Exclusion" or "exclusion": 216 lines, all of
partition `ValidatorExclusionManager` at level NFO. Those 216 lines are
`exclusion-lines.log` (33,048 bytes; its own SHA-256 is the one in the Input table above).
They hold no key and no IP address. The window start and end in the Input table are the first
and last line of the whole log, passed with `--log-start` and `--log-end`. `host-read.txt` is
what the command printed.

**Counts made without the tool** (must match the tables above):

| Count | Host `awk`, whole log | `second-opinion.awk`, 216 lines | `grep -c`, 216 lines | This report |
| --- | --- | --- | --- | --- |
| lines of the partition | 216 | 216 | 216 (`wc -l`) | 216 |
| `Successfully fetched and verified` | 108 | 108 | 108 | 108 |
| `All sources accessible` | 108 | 108 | 108 | 108 cycles ended complete |
| WRN or ERR lines | 0 (all 216 are NFO) | 0 | 0 | 0 failed |
| gaps | | 107 | | 107 |
| shortest gap | | 299759 ms | | 299.759 s |
| longest gap | | 300227 ms | | 300.227 s |
| gaps above 450 s | | 0 | | 0 |

The first draft of `second-opinion.awk` rounded each time to milliseconds before subtracting
and gave 299758 ms for the shortest gap, 1 ms less than the tool, which subtracts in
nanoseconds and then rounds. The script was changed to subtract first; the tool was not changed.

**Tests.** `selftest.py`: 245 checks, 245 passed (`selftest.txt`). `mutants.py`: 371 deliberate
changes to the parser, 371 noticed by the self-test, 0 survived (`mutants.txt`). On its first
run the mutation check had 374 changes and 15 survived: 3 could not change any output and were
removed (they are named at the top of `mutants.py`), 12 were real gaps in the self-test and
were closed with new checks.

**What this log did not exercise.** Every cycle was a complete success, so no failure line, no
reason line, no partial or failed first fetch, no cycle without a closing line, no list change,
no start or stop of the fetcher, no missed interval and no unknown line occurred. Those paths
are covered only by the synthetic fixture (`fixture/fixture.log`), whose lines are typed from
the message texts in the postfiatd source at tag v1.0.9. The interval (300 s) is the source's
default; this log has no `Started with interval` line because the node did not start in this
window.

**Read-only.** No restart, no configuration change, nothing installed, nothing written on the
validator host, no key or token read. Built by a validator operator with Claude Code (AI-assisted).
