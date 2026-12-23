# log-budget

What fills a postfiatd `debug.log`, how much disk a given retention costs, and how far back
the log lets you look. Read-only: the tool reads a log file and writes a JSON file and a report.

- `logbudget.py` - single pass over one log file: lines and bytes per partition, severity,
  message family and hour, plus an arithmetic check of the transaction-database
  "Free pages / Free space" lines. Python standard library only.
- [`FREE-SPACE-LINE.md`](FREE-SPACE-LINE.md) - why "Free space: 17592184537088 bytes" is not disk
  space, field by field, with the postfiatd source.
- `selftest.py`, `fixture/` - 219 checks against a hand-built log with one case per parsing branch.
- `mutants.py` - 153 deliberate faults in the tool; the self-test has to notice each one.
- `sample-run/` - a real run on a testnet validator (postfiatd 1.0.9, info level, on the UNL).
- `reproduce.sh` - reruns the tests and rebuilds the report from the published counts.

## Use

```sh
# on the validator host: stream one rotated file (read-only)
sudo docker exec postfiatd cat /var/log/postfiatd/debug.log-YYYYMMDD-HHMMSS | gzip > one.log.gz

python3 logbudget.py scan one.log.gz --json result.json
python3 logbudget.py report result.json --rotation rotation.json --report REPORT.md
```

`scan` accepts a plain file, a gzip file or `-` for standard input, and reads it once.
A rotated file is a fixed input; the live `debug.log` keeps growing.

`result.json` holds counts and normalised message text only. Before anything is stored, node
keys become `<KEY>`, accounts `<ACCT>`, IP addresses `<IP>`, links `<URL>`, hex strings of 8 or
more characters `<HEX>`, other base58 text of 30 or more characters `<BASE>` and numbers `<N>`;
the family is the first 80 characters of what is left. Check the families before sharing a
result from your own node: a message format this tool has not seen could carry something else.

`--rotation` is optional. It names a small JSON file describing the log files on disk, from
which the report takes the gzip ratio, the retention table and the history window:

```json
{"listing_time": "2026-12-23 06:00:50", "oldest_first_entry": "2026-12-21 09:00:03",
 "files": [{"name": "debug.log", "stored_bytes": 152813, "compressed": false},
           {"name": "debug.log-20261222-210001.gz", "stored_bytes": 7238719,
            "raw_bytes": 112637178, "compressed": true}]}
```

`stored_bytes` is the size on disk and `raw_bytes` the uncompressed size (`gzip -l` prints both).
[`sample-run/host-list.txt`](sample-run/host-list.txt) has the read-only commands that produce these figures.

How lines are counted: a line that starts with a timestamp, `UTC`, `Partition:SEV` is an entry.
Any other line belongs to the entry before it. Lines before the first entry are counted apart.
Every byte, line endings included, is counted exactly once, and the report says whether the
tables add up to the file size.

## Sample run: one validator, 9 hours

Input: `debug.log-20261223-060001`, 112,037,784 bytes, 456,411 lines, SHA-256
`422b432252f1a49c92697e6357425c73d3550d5c423179fd1058baea4b69fed9`, entries from 2026-12-22
21:00:03 to 2026-12-23 06:00:03 UTC. The file was read once. Full tables:
[`sample-run/REPORT.md`](sample-run/REPORT.md).

**Volume.** 3,458 bytes and 14.1 lines per second: 12.4 MB an hour, 298.8 MB a day.

**What fills it.** Two message families are 82.65 % of the bytes:

| Family | Entries | Share of bytes | Why so many |
| --- | --- | --- | --- |
| `Validations` "Recording vote with master key" | 267,600 | 47.51 % | one line per validator per ledger: 25 x 10,704 ledgers |
| `NetworkOPs` "ConsensusLogger Heartbeat Timer" | 32,379 | 35.14 % | one line a second, 1,216 bytes on average |
| the other 29 families | 156,432 | 17.35 % | |

By partition: Validations 47.51 %, NetworkOPs 36.59 %, LedgerConsensus 11.44 %, Protocol 2.49 %,
LedgerMaster 1.07 %, SQLiteDatabaseImp 0.86 %, the rest 0.03 %.

**Severity.** 456,405 of 456,411 entries are info (NFO). Six are warnings (652 bytes); there
are no error or fatal lines. Every entry is a single line.

**Compression.** The four gzip files that logrotate had made hold 450,658,669 bytes in
28,942,289: ratio 0.0642 (15.6 to 1), and 0.0641 to 0.0643 file by file.

**Retention budget** at 298,767,424 bytes a day:

| Days kept | Raw | Gzip-compressed |
| --- | --- | --- |
| 2 | 598 MB | 38 MB |
| 7 | 2.09 GB | 134 MB |
| 14 | 4.18 GB | 269 MB |
| 30 | 8.96 GB | 576 MB |

**History kept now.** The rule on this node is `size 100M`, `rotate 5`, `compress`,
`delaycompress`, `copytruncate`, run by cron once an hour. At 3,458 bytes a second the log passes
100 MiB after 8.4 hours, so the hourly run rotates it every 9 hours at about 112 MB. Right after
a rotation the files reached back 45.0 hours (measured); just before the next one that is about
54 hours. The six files took 141 MB when listed and peak near 254 MB (two uncompressed files of
about 113 MB and four gzip files of about 7.2 MB).

**What a longer history would cost** (written down only; nothing was changed on the node). Each
rotated file covers 9 hours, so 7 days need `rotate 19`, 14 days `rotate 38`, 30 days `rotate 80`.
With one live and one uncompressed file as now, that is about 0.36 GB, 0.49 GB and 0.80 GB of
disk. The same filesystem had 58.9 GB available. A lower log level would shrink the log to
almost nothing (652 bytes of warnings in this file), but the info lines are what incident
timelines and the other log tools in this repository read, so the trade is history against
detail, not disk.

**Free-space line.** 3,239 lines, one every 10 s, all with the same values; the arithmetic
holds in every one. See [`FREE-SPACE-LINE.md`](FREE-SPACE-LINE.md).

## Checks

- The host hashed the bytes it sent; the hash, line count and byte count of the received copy
  are equal to them ([`sample-run/host-read.txt`](sample-run/host-read.txt)).
- `awk` counted lines and bytes per partition and severity on the same copy, without the tool.
  `reproduce.sh` adds up `result.json` and compares it with that count
  ([`sample-run/awk-counts.txt`](sample-run/awk-counts.txt)).
- Self-test: 219 passed, 0 failed ([`sample-run/selftest.txt`](sample-run/selftest.txt)).
- Mutants: 153 of 153 caught ([`sample-run/mutants.txt`](sample-run/mutants.txt)).
- `sh reproduce.sh` output: [`sample-run/transcript.txt`](sample-run/transcript.txt).

## Limits

- One node, one 9-hour file, a quiet testnet. Volume follows ledger rate, validator count and
  peer requests, so measure your own node before sizing a disk.
- The raw log is not published: it names every validator in every round. What can be rerun
  from this folder is the tests on the fixture and the report from the published counts. The
  parse of the real file cannot be repeated without the file.
- `copytruncate` copies the log and then empties it; lines written in between are lost. That
  gap was not measured here.
- Message families are a display grouping (first 80 characters after replacing identifiers),
  not the node's own message catalogue. Two source messages that start alike fall into one
  family, and one message can split in two when a field is sometimes a number and sometimes
  a hash (`Position change: CTime <N>, tx <N>` and `... tx <HEX>` here).
- The gzip ratio is logrotate's default gzip on this node's files.
- No validator state or configuration was changed: the node was only read (`cat`, `stat`,
  `gzip -l`, `head`, `tail`, `df`, `grep` on the logrotate rule).

Built by a validator operator with Claude Code (AI-assisted), working under the operator's direction.
