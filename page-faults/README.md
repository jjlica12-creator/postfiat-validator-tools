# page-faults

Which threads of a postfiatd node take page faults, how many are major, and
what can the kernel's counters say about why? A short operator note with
checked kernel references, a read-only collector, and a small tool that turns
the samples into per-thread and per-ledger figures, reconciles the thread,
process, cgroup and host counters, and grades the result. Neighbours:
`../swap-activity` (swap counters and the process's major fault rate),
`../thread-cpu` and `../cpu-wait` (CPU per thread), `../page-cache` (which
files are resident).

| File | What it is |
| --- | --- |
| `NOTE.md` | where the kernel counts a fault at each of the four levels; why "major" means two different things; how the levels relate; what the other cgroup counters add; how the tool counts and grades, with every limit and why; what counters cannot tell |
| `refs.tsv`, `check-refs.sh` | the note's 87 references as data (tag, repository, path, line, text), checked against the files at Linux v7.0 |
| `host-collect.sh` | read-only collector: N samples of every thread's and the process's fault counters, six keys of the container cgroup's `memory.stat` and of `/proc/vmstat`, plus the validated ledger number; prints to stdout, writes nothing on the host |
| `pagefaults.py` | reads the collector's text; prints process figures, one line per thread and per thread name (minor, major, share, per ledger), faults per interval, the exited-thread reconciliation, cgroup and host figures, a `cause` line and eleven graded checks with their limits |
| `recount.awk`, `compare.sh` | independent awk recount and a figure-by-figure comparison with the tool |
| `fixtures/` | `base.txt` (three samples: threads that stay, exit, appear and pass through; swap-in) and `mini.txt` (two samples, everything OK), the expected output typed by hand (`*.expected.txt`) and `EXPECTED.md`, the hand working |
| `selftest.py` | one line per check with the expected value; also runs the collector on a made-up `/proc` and cgroup tree |
| `mutants.py` | error injection: one small fault per run in the tool, the collector, the recount or the comparison; each must make the self-test fail |
| `make-report.sh` | builds `REPORT.md` for a run folder, including the raw first and last sample lines and the subtractions |
| `sample-run/` | one live 15-minute run on a testnet validator: `collect.txt`, `REPORT.md` and the complete check outputs |

## Use

```
ssh HOST 'bash -s 16 60' < host-collect.sh > run/collect.txt 2> run/collect.err
python3 pagefaults.py run/collect.txt     # exit 0 OK, 1 WATCH, 2 ALERT, 3 UNKNOWN
bash compare.sh run/collect.txt           # tool against the awk recount
bash make-report.sh run > run/REPORT.md
```

The collector asks Docker (with `sudo`) for the container's process id, start
time and restart count, makes an unprivileged `server_info` call on
127.0.0.1:5005 for the ledger number, and needs GNU `date`. Everything else it
reads is world-readable. Arguments: samples, seconds between samples,
container name. It prints no host name, address, key or cgroup path. The
`ROOT=` and `PID=` switches exist for the self-test. Python 3 standard library
only; `check-refs.sh` needs `curl`.

## Check it yourself

From a fresh clone, in this folder (no validator needed):

```
python3 selftest.py | tail -n 1                      # checks=908 passed=908 failed=0
python3 mutants.py | tail -n 1                       # mutants=166 killed=166 survived=0 (a few minutes)
bash check-refs.sh | tail -n 1                       # refs=87 ok=87 failed=0
python3 pagefaults.py sample-run/collect.txt | diff - sample-run/tool-output.txt && echo same
bash compare.sh sample-run/collect.txt | tail -n 1   # figures=114 mismatches=0
shasum -a 256 -c SHA256SUMS
```

## Limits

Sampled once a minute, so a burst inside an interval averages out. A thread's
faults between its last sample and its exit, and those of threads that live
between two samples, are not attributed. The cgroup figures cover every
process in the container. Counters cannot say which file or address a fault
was for or how long it waited. The limits behind the grades are this tool's
own working values (NOTE.md section 6). The references are to mainline Linux
v7.0; a distribution kernel may differ. The sample run is one node and 15
minutes.
