# thread-cpu

Which threads of a postfiatd node use the CPU, and what do the thread names
mean? A short operator note with checked source references, a read-only
collector, and a small tool that turns the samples into per-thread and
per-name figures and reconciles them with the process totals.

| File | What it is |
| --- | --- |
| `NOTE.md` | where thread names come from (and why some never show), each name mapped to the postfiatd 1.0.9 source, the counters, how the tool counts and grades, limits |
| `refs.tsv`, `check-refs.sh` | the note's 64 references as data (tag, repository, path, line, text), checked against the files at their tags |
| `host-collect.sh` | read-only collector: N samples of `/proc/PID/stat` and every thread's `stat`, `schedstat`, `status` and `comm`, plus the validated ledger number; prints to stdout, writes nothing on the host |
| `threadcpu.py` | reads the collector's text; prints CPU seconds (user, system), share, run-queue wait, switches and lifecycle per thread and per name, a reconciliation row and five graded checks |
| `recount.awk`, `compare.sh` | independent awk recount and a figure-by-figure comparison with the tool |
| `fixtures/` | `base.txt`, a hand-written three-sample input that covers every lifecycle case, and `EXPECTED.md`, the hand working |
| `selftest.py` | one line per check; also runs the collector on a made-up `/proc` tree |
| `mutants.py` | error injection: one small fault per run in the tool or the collector, each must make the self-test fail |
| `make-report.sh` | builds `REPORT.md` for a run folder |
| `sample-run/` | one live 15-minute run on a testnet validator: `collect.txt`, `REPORT.md` and the check outputs |

## Use

```
ssh HOST 'bash -s 16 60' < host-collect.sh > run/collect.txt 2> run/collect.err
python3 threadcpu.py run/collect.txt      # exit 0 OK, 1 WATCH, 2 OFF, 3 UNKNOWN
bash compare.sh run/collect.txt           # tool against the awk recount
python3 selftest.py && python3 mutants.py && bash check-refs.sh
```

The collector needs `sudo docker inspect` for the container's process id and
start time, an unprivileged `server_info` on 127.0.0.1:5005 for the ledger
number, and GNU `date`. Arguments: samples, seconds between samples, container
name. It prints no host name, address or key. It expects the node in a Docker
container; the `ROOT=` and `PID=` switches exist for the self-test. Python 3 standard library only; `check-refs.sh` needs `curl`.

## Limits

Threads that live for less than the sampling interval are not seen; their CPU
time shows only as the unattributed remainder. Names are the kernel's 15
characters and several threads can share one (NOTE.md section 1). The tool
says which thread used the CPU, not which function. Tolerances are the note's
own (section 4), not kernel constants.
