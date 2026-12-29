# thread-io

Which threads of a postfiatd node read and write the disk, how much per
ledger, and why the per-thread figures do not add up to the process total?
A short operator note with checked kernel and source references, a read-only
collector, and a small tool that turns the samples into per-thread figures,
reconciles them with the process, and shows the share of threads that have
exited.

| File | What it is |
| --- | --- |
| `NOTE.md` | the seven `/proc/PID/io` counters, page cache against storage, process against thread accounting and the exited-thread total, which postfiatd 1.0.9 threads do node store, SQLite, log and online-delete I/O, how the tool counts and grades, what to look at, limits |
| `refs.tsv`, `check-refs.sh` | the note's 69 references as data (tag, repository, path, line, text), checked against the files at their tags (Linux v7.0, postfiatd v1.0.9, NuDB 2.0.9) |
| `host-collect.sh` | read-only collector: N samples of `/proc/PID/io` and every thread's `io`, `stat` and `comm`, plus the validated ledger number; prints to stdout, writes nothing on the host |
| `threadio.py` | reads the collector's text; prints the seven counters per thread and per name, shares of the process total, bytes per ledger, per-interval process figures, a reconciliation row per counter, the since-start table with the exited-thread total, and five graded checks |
| `recount.awk`, `compare.sh` | independent awk recount and a figure-by-figure comparison with the tool |
| `fixtures/` | `base.txt`, a hand-written three-sample input with a thread that exits and one that is born, and `EXPECTED.md`, the hand working |
| `selftest.py` | one line per check (counter resets, threads appearing or exiting, unreadable files, incomplete runs); also runs the collector on a made-up `/proc` tree |
| `mutants.py` | error injection: one small fault per run in the tool or the collector, each must make the self-test fail |
| `make-report.sh` | builds `REPORT.md` for a run folder |
| `sample-run/` | one live 15-minute run on a testnet validator: `collect.txt`, `REPORT.md` and the complete check outputs |

## Use

```
ssh HOST 'sudo bash -s 16 60' < host-collect.sh > run/collect.txt 2> run/collect.err
python3 threadio.py run/collect.txt       # exit 0 OK, 1 WATCH, 2 OFF, 3 UNKNOWN
bash compare.sh run/collect.txt           # tool against the awk recount
bash make-report.sh run > run/REPORT.md
```

The collector must run as root (or as the user the node runs as), because the
kernel shows the `io` files to nobody else. It asks Docker for the container's
process id and start time, makes an unprivileged `server_info` call on
127.0.0.1:5005 for the ledger number, and needs GNU `date`. Arguments:
samples, seconds between samples, container name. It prints no host name,
address or key. The `ROOT=` and `PID=` switches exist for the self-test.
Python 3 standard library only; `check-refs.sh` needs `curl`.

## Check it yourself

From a fresh clone, in this folder (no validator needed):

```
python3 selftest.py | tail -n 1                      # checks=279 passed=279 failed=0
python3 mutants.py | tail -n 1                       # mutants=143 killed=143 survived=0 (a few minutes)
bash check-refs.sh | tail -n 1                       # refs=69 ok=69 failed=0
python3 threadio.py sample-run/collect.txt | diff - sample-run/tool-output.txt && echo same
bash compare.sh sample-run/collect.txt | tail -n 1   # figures=87 mismatches=0
shasum -a 256 -c SHA256SUMS
```

## Limits

The counters say which thread, not which file. Threads that live for less
than the sampling interval are seen only in the exited total. `write_bytes`
is counted when a page is made dirty, not when it reaches the device. The
grades are about the measurement, not about whether the amount of I/O is
healthy. The sample run is one node and 15 minutes.
