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
