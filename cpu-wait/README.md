# cpu-wait

Is a postfiatd node waiting for a CPU, which threads wait, and is it
run-queue delay, cgroup throttling, CPU pressure or stolen time? A short
operator note with checked kernel and postfiatd references, a read-only
collector, and a small tool that turns the samples into graded figures. It
continues `../thread-cpu`, which says which threads use the CPU and lists
their waiting time without grading it or looking at the cgroup or the host.

| File | What it is |
| --- | --- |
| `NOTE.md` | the four ways to wait for a CPU and where the kernel counts each; postfiatd's thread counts; what the collector reads; how the tool counts and grades, with every limit and why; what an operator can take from it; limits |
| `refs.tsv`, `check-refs.sh` | the note's 66 references as data (tag, repository, path, line, text), checked against the files at their tags (Linux v7.0, postfiatd v1.0.9) |
| `host-collect.sh` | read-only collector: N samples of every thread's `schedstat` and context-switch counters, the container cgroup's `cpu.stat` and `cpu.pressure`, the host's CPU pressure, `/proc/stat` and load, plus the validated ledger number; prints to stdout, writes nothing on the host |
| `cpuwait.py` | reads the collector's text; prints process figures, one line per thread and per thread name (run, wait, share, wait per timeslice, switches per ledger, grade), waiting per interval, throttling, pressure, host figures, three reconciliations and fourteen graded checks with their limits |
| `recount.awk`, `compare.sh` | independent awk recount and a figure-by-figure comparison with the tool |
| `fixtures/` | `base.txt` (three samples: threads that wait, exit, appear and pass through; throttling, pressure and stolen time over their limits), `mini.txt` (two samples, everything OK) and `EXPECTED.md`, the hand working |
| `selftest.py` | one line per check with the expected value; also runs the collector on a made-up `/proc` and cgroup tree |
| `mutants.py` | error injection: one small fault per run in the tool or the collector, each must make the self-test fail |
| `make-report.sh` | builds `REPORT.md` for a run folder |
| `sample-run/` | one live 15-minute run on a testnet validator: `collect.txt`, `REPORT.md` and the complete check outputs |

## Use

```
ssh HOST 'bash -s 16 60' < host-collect.sh > run/collect.txt 2> run/collect.err
python3 cpuwait.py run/collect.txt        # exit 0 OK, 1 WATCH, 3 UNKNOWN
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
python3 selftest.py | tail -n 1                      # checks=644 passed=644 failed=0
python3 mutants.py | tail -n 1                       # mutants=138 killed=138 survived=0 (a few minutes)
bash check-refs.sh | tail -n 1                       # refs=66 ok=66 failed=0
python3 cpuwait.py sample-run/collect.txt | diff - sample-run/tool-output.txt && echo same
bash compare.sh sample-run/collect.txt | tail -n 1   # figures=88 mismatches=0
shasum -a 256 -c SHA256SUMS
```

## Limits

Sampled once a minute, so a burst inside an interval averages out. Waiting is
charged when it ends. Threads that live shorter than an interval are not seen.
The limits behind the grades are this tool's own working values (NOTE.md
section 4). The grades say whether threads waited for a CPU, not whether the
node was slow. The sample run is one node and 15 minutes.
