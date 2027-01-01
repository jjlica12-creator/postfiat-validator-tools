# proc-census

Which processes other than the node run in a validator container's cgroup, how
often do they start, how long do they live, and how much of the cgroup's CPU
time and page faults is theirs? A short operator note with checked kernel
references, a read-only collector that polls `cgroup.procs`, and a small tool
that lists the processes by name, reconciles the cgroup's counters against the
node and the processes seen, and states the remainder as the bound on what
polling missed. Neighbours: `../thread-cpu` and `../page-faults` look at the
node's own threads, `../fd-census` at its descriptors; this one looks at
everything else in the cgroup.

| File | What it is |
| --- | --- |
| `NOTE.md` | what `cgroup.procs`, `pids.current`/`pids.peak`, `cpu.stat`, `memory.stat` and `/proc/PID/stat` show; why a parent's `c` fields see children that polling misses; how the tool counts and grades; what the remainder means; limits |
| `refs.tsv`, `check-refs.sh` | the note's references as data (tag, repository, path, line, text), checked against the files at Linux v7.0 |
| `host-collect.py` | read-only collector: polls `cgroup.procs`, and for each process other than the node records name, parent's name, number of arguments (never the arguments), first and last sighting and counters; cgroup, node and shim counters every minute; prints to stdout, writes nothing on the host |
| `proccensus.py` | reads the collector's text; prints the processes, figures per name and per interval, the reconciliation for CPU time, page faults and major faults, what parents reaped, the polling bound and eight graded checks |
| `recount.awk`, `compare.sh` | independent awk recount and a figure-by-figure comparison with the tool |
| `fixtures/` | `base.txt` (five processes: one there before, two from outside, one whose name changes, one child of a helper, one still alive) and `mini.txt` (most inputs missing), expected outputs and `EXPECTED.md`, the hand working |
| `selftest.py` | hand-worked figures, whole outputs, one input removed or changed at a time, the collector on a stand-in machine (including that arguments never reach the output), exit codes, the recount |
| `mutants.py` | error injection: one small fault per run in the tool, the collector or the recount; each must make the self-test fail |
| `make-report.sh` | builds `REPORT.md` for a run folder, including every raw line and the arithmetic |
| `sample-run/` | one live 15-minute run at 0.1 s on a testnet validator, a 7-minute run at 0.01 s, `REPORT.md` and the complete check outputs |

## Use

```
ssh HOST 'sudo python3 - 900 0.1 60' < host-collect.py > run/collect.txt 2> run/collect.err
python3 proccensus.py run/collect.txt     # exit 0 OK or WARN, 1 FAIL, 2 UNKNOWN, 3 not readable
bash compare.sh run/collect.txt           # tool against the awk recount
bash make-report.sh run > run/REPORT.md
```

Arguments of the collector: seconds to run, seconds between polls, seconds
between counter lines, container name (`postfiatd`). It needs root (another
user's `/proc/PID/cmdline` is read to count arguments) and Docker, which it asks
for the container's process id, start time and restart count. It prints PIDs,
command names and counters. It prints no argument, address, host name, key,
path or cgroup name. Python 3 standard library only; `check-refs.sh` needs
`curl`.

If an input is missing (an unreadable cgroup file, no shim, a counter line that
failed) the collector prints `-` or `missing` and the check that needs it is
graded UNKNOWN.

A poll every 0.1 s costs little, but it will not see a command that lives for
less than that; the counters still show that it ran (see `NOTE.md` section 5
and the sample report). Use a shorter interval (0.01 s) for a few minutes to put
names on such commands.

## Check it yourself

From a fresh clone, in this folder (no validator needed):

```
python3 selftest.py | tail -n 1                      # selftest: N passed, 0 failed
python3 mutants.py | tail -n 1                       # mutants=N killed=N survived=0 notapplied=0 (about two minutes)
bash check-refs.sh | tail -n 1                       # refs=63 ok=63 failed=0
python3 proccensus.py sample-run/collect.txt | diff - sample-run/tool-output.txt && echo same
bash compare.sh sample-run/collect.txt | tail -n 1   # figures=90 mismatches=0
shasum -a 256 -c SHA256SUMS
```

## Limits

Polling is a snapshot: a process shorter than the gap between two polls can be
missed, and the end of every seen process's life is not in its last counters.
A process's counters cover its whole life, the cgroup's only its time in the
cgroup, so the remainder can be negative. Names can be set by a process;
arguments are not recorded on purpose. The 5 % limits are working values. The
sample run is one window on one node, and a reader cannot replay it: it rests
on the published raw lines and the hash the host printed. See `NOTE.md`
sections 4 to 6 and the report.
