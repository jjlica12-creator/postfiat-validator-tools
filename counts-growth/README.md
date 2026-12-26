# counts-growth

Does the node's own `get_counts` explain why its memory keeps growing?

- **[NOTE.md](NOTE.md)**: what each group of numbers in the admin RPC `get_counts` means in
  postfiatd 1.0.9, with source file and line references, and what the call cannot see.
- **`countsgrowth.py`**: compares two or more saved `get_counts` answers (standard library
  only). The oldest answer is compared with all later ones; a counter counts as growing only
  when the old value lies below the whole later range.
- **[sample-run/REPORT.md](sample-run/REPORT.md)**: one live comparison on one testnet
  validator: an answer from 2026-12-19 against 16 answers from 2026-12-26 of the same process
  run, next to the process's memory lines and the host's sysstat history.

Everything that touches a validator here is read-only: one admin RPC call per sample, two
`docker inspect` calls, reads of `/proc/PID/status` and of sysstat's own history files. Nothing
is written, restarted, changed or installed on the host.

## Files

| File | What it is |
| --- | --- |
| `NOTE.md` | The operator note. Written by hand. |
| `refs.tsv` | Every source reference of the note: path at tag `v1.0.9`, line, text on that line. |
| `check-refs.sh` | Fetches the referenced files at the tag and checks every row of `refs.tsv`. Needs the network. |
| `countsgrowth.py` | The comparison tool. |
| `host-series.sh` | Takes a short series of answers with the process's memory lines. Prints to standard output only. |
| `host-sysstat.sh` | Prints sysstat's memory and swap history without the host name. Prints to standard output only. |
| `selftest.py`, `fixture/` | Self-test on a hand-made fixture; expected values typed by hand. |
| `mutants.py` | Mutation run: one-change copies of the tool, each must fail the self-test. |
| `second-opinion.awk` | Counts the main figures a second way, sharing no code with the tool. |
| `make-report.sh`, `reproduce.sh` | Build the sample report; build it again and compare everything. |
| `sample-run/` | Input, report, CSV, outputs of the checks, and the hand-written report sections. |
| `SHA256SUMS` | Checksums of every file in this folder. |

## Use

On the validator host (or through ssh), read-only:

```sh
ssh VALIDATOR_HOST sh -s -- 16 60 postfiatd < host-series.sh > series.jsonl
ssh VALIDATOR_HOST sh -s < host-sysstat.sh > sysstat-memory.txt
```

Anywhere with Python 3:

```sh
python3 countsgrowth.py OLD-ANSWER.json series.jsonl --sysstat sysstat-memory.txt \
    --csv counters.csv --report REPORT.md
```

`OLD-ANSWER.json` is any earlier `get_counts` answer of the same process run, saved as the node
gave it. Keep one every day or week and the comparison gets better. The tool stops with exit
code 3 when the times and uptimes show that the answers come from different process runs.

Statuses: `growing`, `shrinking`, `flat`, and `incomplete` when a counter is not listed in the
first or the last answer (an answer taken with the default `min_count` lists only classes with
at least 10 objects). `--flat-pct` (default 5) and `--flat-abs` (default 0) set how far outside
the later range the old value must lie.

## Check it yourself

```sh
sh reproduce.sh            # self-test, report rebuilt and compared, awk recount, note references
sh reproduce.sh --mutants  # the same plus the mutation run (about 5 minutes more)
sh check-refs.sh           # source references against the tagged source (needs the network)
shasum -a 256 -c SHA256SUMS
```

## Limits

- The tool compares counts. `get_counts` has no sizes, so no tool can turn it into bytes.
- The sample run has one old answer and one 15-minute series. It shows where the old answer
  lies relative to today's swing; it is not a trend line.
- The old answer in the sample run was taken with the default `min_count`, so 19 classes that
  had fewer than 10 objects then cannot be compared.
- The same-run check needs the time each answer was taken. An answer saved without a time is
  placed by its uptime and reported as not checked.
