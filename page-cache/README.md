# page-cache

Which of a validator's files are in the kernel's page cache, how much of the
cgroup's and the host's file cache they are, and how that moves over 15 minutes.
Read-only. Python standard library, bash and awk; Linux 6.5 or later on the node
host (the `cachestat` system call). Nothing is installed and nothing is written
on the host.

| file | what it is |
| --- | --- |
| [`NOTE.md`](NOTE.md) | operator note with 87 source references |
| `refs.tsv`, `check-refs.sh` | the references as data, and the script that checks each against the tagged source |
| `host-collect.py` | collector: per-file cached, dirty, writeback and evicted pages (cachestat), the cgroup's `memory.stat`, the host's `/proc/meminfo` |
| `pagecache.py` | analyzer: per file, per role, per sample, per interval; nine graded checks; verdict OK, WARN or UNKNOWN |
| `recount.awk`, `compare.sh` | independent recount in awk and the figure-by-figure comparison |
| `fixtures/` | a three-sample fixture, the expected output and the hand working (`EXPECTED.md`) |
| `selftest.py`, `mutants.py` | self-test (analyzer, collector on a made-up /proc tree, awk recount) and error injection |
| `overlay-check.py` | two-line demonstration of the overlay effect described in NOTE.md section 2 |
| `make-report.sh` | builds `REPORT.md` for a run folder |
| [`sample-run/`](sample-run/) | one live run on a testnet validator with its report |

## Use

```
ssh HOST 'sudo python3 - 16 60' < host-collect.py > collect.txt 2> collect.err
python3 pagecache.py collect.txt          # exit 0 OK, 1 WARN, 2 UNKNOWN, 3 unreadable
bash compare.sh collect.txt               # awk recount, exit 0 when all figures match
```

Arguments of the collector: number of samples, seconds between them, container
name (default `postfiatd`). It needs root on the host because other users'
processes and files are read through `/proc/PID`. It prints file roles, base
names of known kinds of file (`nudb.dat`, `ledger.db`, `debug.log`, libraries),
inode numbers, sizes and page counts; no paths, no addresses, no file content.

## Checks

```
python3 selftest.py        # 589 checks
python3 mutants.py 4       # 164 changes, each must make the self-test fail
bash check-refs.sh         # 87 references (needs network access to raw.githubusercontent.com)
shasum -a 256 -c SHA256SUMS
```
