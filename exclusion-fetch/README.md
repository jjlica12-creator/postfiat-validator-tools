# exclusion-fetch

Is my node still fetching the validator exclusion list, and what do those log lines mean?

A postfiatd node fetches a signed exclusion list from each configured source every five
minutes and logs the result under the partition `ValidatorExclusionManager`. This folder has:

| File | What it is |
| --- | --- |
| [`NOTE.md`](NOTE.md) | Operator note: what the exclusion list is, where the source and the interval come from, every log message of the fetcher and the manager with what the node does in each case, what to check, and six things in the code worth knowing. File-and-line references to the postfiatd source at tag `v1.0.9`. |
| [`exclfetch.py`](exclfetch.py) | Parser (Python 3 standard library). Reads a `debug.log` once and reports fetch cycles, successes and failures by message, gaps between cycles (shortest, median, longest), missed intervals, sources seen, and every line of the partition it does not recognise. Writes a Markdown report and a CSV with one row per cycle. |
| [`fixture/fixture.log`](fixture/fixture.log) | Synthetic log with every message the source can write, including every failure. |
| [`selftest.py`](selftest.py) | 245 checks against values written by hand. |
| [`mutants.py`](mutants.py) | 371 deliberate changes to the parser; each must make the self-test fail. |
| [`second-opinion.awk`](second-opinion.awk) | The main counts again, without the parser. |
| [`sample-run/`](sample-run/) | One real run: nine hours of a testnet validator's log. [`REPORT.md`](sample-run/REPORT.md), [`fetches.csv`](sample-run/fetches.csv), the 216 input lines, the host command and its output, awk and grep counts, test results. |
| [`reproduce.sh`](reproduce.sh) | Rebuilds the sample run from the published input and compares byte for byte. |
| `SHA256SUMS` | SHA-256 of every file in this folder. |

## Use

```sh
# whole log (the tool takes the window from the first and last line)
python3 exclfetch.py debug.log --report REPORT.md --csv fetches.csv

# straight from a container, nothing written on the host
docker exec postfiatd cat /var/log/postfiatd/debug.log | python3 exclfetch.py - --report REPORT.md
```

If the input holds only this partition's lines, give the window with `--log-start` and
`--log-end` (same form as the log's own times). The interval is taken from the log's
`Started with interval N seconds` line if there is one, else 300 s; `--interval` overrides it.
A gap of more than 1.5 intervals between two cycles counts as missed intervals.

A fetch cycle is the group of per-source result lines up to the closing line
(`All sources accessible`, `Only X/Y sources accessible` or `Initial fetch failed`). The node
writes no closing line when every source fails after the first fetch (see `NOTE.md`, section
6); the parser closes such a cycle when the same source reports again, and marks it
`no_summary`.

## The sample run in one paragraph

2026-12-23 15:00 to 2026-12-24 00:00 UTC, postfiatd 1.0.9, one source: 108 fetch cycles, all
108 complete (108 fetched-and-verified lines, 0 failures), gaps between 299.759 s and
300.227 s (median 300.001 s), no missed interval, no list change, no unknown line. The log
exercised none of the failure paths; those are tested with the fixture only.

## Check it yourself

```sh
python3 selftest.py | tail -n 1     # 245 checks: 245 passed, 0 failed
python3 mutants.py | tail -n 1      # 371 mutants: 371 caught, 0 survived, 0 not applied
sh reproduce.sh | tail -n 1         # == result: 0 mismatches
```

## Limits

- One node, one nine-hour log, one source, no failures seen live.
- Reason lines (`Public key mismatch` and the like) do not name their source; the parser
  attaches them to the next per-source result line. A reason line left over at the end of the
  file or at a stop stays with the cycle that is still open.
- With several sources, a cycle is split only when a source reports a second time; two
  cycles in which different sources each report once would be read as one.
- The parser reads a plain-text log; decompress a rotated `.gz` first (`gzip -dc file | python3 exclfetch.py -`).

Read-only: the tool opens one file for reading and writes the two outputs you name.
Built by a validator operator with Claude Code (AI-assisted).
