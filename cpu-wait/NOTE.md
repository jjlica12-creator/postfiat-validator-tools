# Is my validator waiting for a CPU, and which threads wait?

A note for operators of a postfiatd node that runs in Docker on Linux. Every
statement about the kernel or about postfiatd is tied to a line in `refs.tsv`
(Linux v7.0, postfiatd v1.0.9), which `check-refs.sh` checks against the
source. References are written as `file:line`.

It continues `../thread-cpu`, which says which threads use the CPU. That tool
already collects each thread's waiting time and prints it as a column
(`wait_s`, `wait_pct`), but it does not grade it, does not say what kind of
waiting it is, and reads nothing about the container's cgroup or the host.
This tool takes the same per-thread lines and adds the rest. It does not
repeat the CPU-share figures.

## 1. Four different ways to "wait for a CPU"

| What | Where it is counted | What it means |
| --- | --- | --- |
| Run-queue delay | per thread, `/proc/PID/task/TID/schedstat`, second number | the thread was ready to run and was not on a CPU |
| Throttling | per cgroup, `cpu.stat`: `nr_throttled`, `throttled_usec` | the container used up its CPU quota and was stopped until the next period |
| CPU pressure (PSI) | per cgroup `cpu.pressure`, per host `/proc/pressure/cpu` | time during which at least one task of the group waited for a CPU |
| Stolen time | per host, `/proc/stat` first line, eighth number | the virtual machine itself was not given a CPU by the hypervisor |

### Run-queue delay

`schedstat` holds three numbers: time on a CPU in nanoseconds, time waiting
on a run queue in nanoseconds, and the number of timeslices
(`Documentation/scheduler/sched-stats.rst:196-198`, printed by
`fs/proc/base.c:518-520`). The clock of the second number starts when a
thread that is ready to run is put on a run queue
(`kernel/sched/stats.h:298`, `:301`, called at `kernel/sched/core.c:2112`). It
stops when the thread gets a CPU (`stats.h:266`, `:278`, `:280`) or is taken
off the queue without having run (`stats.h:253`, `:255`, called at
`core.c:2130`). A thread that is taken off a CPU while it still wants to run
starts waiting again at once (`stats.h:318-319`). The third number goes up by
one each time a waiting thread arrives on a CPU (`stats.h:282`), so waiting
time divided by it is the mean wait before one turn.

If the kernel was built or started without this accounting, the file reads
`0 0 0` (`base.c:514-515`). The tool then has nothing to divide by and says
UNKNOWN.

`/proc/PID/schedstat` (without `task/TID`) is the first thread only, not the
process. The process figures here are sums over the threads.

### Context switches

A thread's `status` file has two counters (`fs/proc/array.c:400-401`). When
the scheduler switches a thread out, it counts the switch as involuntary
unless the thread is blocking (`core.c:6822`, `:6848`). Voluntary: the thread
went to sleep or waited for something. Involuntary: it still wanted to run
and was taken off. A high involuntary share means threads are competing for
the CPU.

### Throttling

`cpu.max` holds a quota and a period; `max` means no limit, and that is the
default (`Documentation/admin-guide/cgroup-v2.rst:1195`, `:1202`,
`core.c:9446`). With a quota, the kernel counts periods, the periods in which
the group was stopped, and for how long (`cgroup-v2.rst:1157-1159`,
`kernel/sched/fair.c:6263`, `:6282`, `:6066`, printed at `core.c:10043-10044`).
With no quota these three stay at zero and throttling cannot happen.
`usage_usec` counts the CPU time of all processes in the cgroup
(`cgroup-v2.rst:1147-1150`, `kernel/cgroup/rstat.c:734`), not only the node:
anything started inside the container (a health check run with `docker exec`,
for example) is in it. `cpu.weight` (default 100, `cgroup-v2.rst:1165`) only
matters when several groups compete.

### Pressure (PSI)

The `some` line is the share of time in which at least some tasks were
stalled; `full` is the share in which all non-idle tasks were stalled at once
(`Documentation/accounting/psi.rst:45-48`). For the CPU, per CPU and group:
`some` when more tasks are runnable than are running, `full` when tasks are
runnable and none of the group is running (`kernel/sched/psi.c:259-263`).
`total` is the stall time in microseconds (`psi.rst:62-63`, `psi.c:1280`); the
tool uses only `total`, first and last sample. At host level CPU `full` is
undefined and printed as zero (`psi.rst:57`). The cgroup file is
`cpu.pressure` (`cgroup-v2.rst:1218`).

Pressure is wall-clock time with at least one waiter; run-queue delay is
added up per thread. Two threads waiting during the same millisecond add two
milliseconds of delay and one of pressure, so the two figures need not be
equal. The cgroup's pressure also covers every other process in the cgroup
and threads the samples never saw. In the sample run the cgroup's pressure
time was larger than the summed thread delay; the run does not say why.

### Stolen time

The eighth number of the first line of `/proc/stat` is "involuntary wait"
(`Documentation/filesystems/proc.rst:1592`, `fs/proc/stat.c:134`): time in
which the virtual CPU was ready and the hypervisor ran something else. On a
cloud instance this is the one figure that shows a busy or throttled host
machine. This note does not establish how stolen time shows in a thread's
`schedstat`; the tool prints the two side by side and does not subtract one
from the other.

## 2. postfiatd's threads

A node with few cores still starts many threads. The job queue gets
`2 + min(cores, 4)` workers on a small node
(`src/xrpld/app/main/Application.cpp:322`, named `JobQueue`,
`src/xrpld/core/detail/JobQueue.cpp:39`). The network I/O service gets one
thread on one core or on a two-core node of the smallest size, otherwise six
(`Application.cpp:263-267`, named `io svc #N`, `BasicApp.cpp:33`). There are
also prefetch threads (`Database.cpp:62`) and helpers. With more busy threads
than cores some waiting is normal; the question is how much.

## 3. What the collector reads

`host-collect.sh` runs on the host, prints to stdout and writes nothing. Per
sample: `/proc/PID/stat` before and after the thread loop (process CPU ticks,
start time), one line per thread (`stat`, `schedstat`, `status`, `comm`), the
cgroup's `cpu.stat`, the number of lines in `cgroup.procs` and
`cgroup.threads` (`cgroup-v2.rst:886`, `:912`), `cpu.pressure`, the host's
`/proc/pressure/cpu`, the first line of `/proc/stat`, `/proc/loadavg`
(`proc.rst:745`), and the validated ledger number from one unprivileged
`server_info` call. Once per run: kernel, clock ticks, CPU count, `cpu.max`,
`cpu.weight`, and the container's start time and restart count before and
after. A file that cannot be read gives a `missing` line, not a silent gap.
The cgroup path is found from `/proc/PID/cgroup` and is not printed.

## 4. How the tool counts and grades

Everything is "last sample minus first sample". A thread that appears after
the first sample counts from zero (its counters start at zero); a thread that
leaves counts up to its last sample, so its final moments are missing. The
`interval` lines give the same waiting figure per pair of samples, to show
whether it came evenly or in one burst.

The limits are this tool's own working values, not kernel or postfiatd
numbers. A value at the limit is WATCH. Change them in `LIM` at the top of
`cpuwait.py`.

| Check | Value | WATCH when | UNKNOWN when | Why this limit |
| --- | --- | --- | --- | --- |
| `wait_share` | all threads: waiting / (running + waiting) | 10 % or more | nothing ran or waited | one tenth of the time the node wanted a CPU it did not have one |
| `wait_per_slice` | waiting / timeslices, microseconds | 1000 or more | no timeslices | a mean of a millisecond before each turn is visible next to a ledger interval of a few seconds |
| `threads_waiting` | threads with a share of 20 % or more that also waited 0.1 % of the window or more | one or more | (a thread whose counters went backwards is graded UNKNOWN and counted under `counters_forward`) | the floor keeps threads that hardly run from being flagged for a few microseconds |
| `involuntary` | involuntary / all context switches | 50 % or more | no switches | most switches are then forced |
| `throttling` | throttled periods in the window | any, or any throttled time | `cpu.stat` or `cpu.max` missing, or a counter went backwards | a node should never be stopped by a quota |
| `pressure_cgroup`, `pressure_host` | PSI `some` time / window | 5 % or more | file missing or counter went backwards | |
| `steal` | stolen ticks / all host ticks | 2 % or more | line missing, a counter went backwards, or no ticks | |
| `cgroup_other` | (cgroup CPU time - process CPU time) / cgroup CPU time | 5 % or more: the cgroup figures are then not mainly the node's | `cpu.stat` missing, no cgroup CPU time, or the cgroup used less than the process beyond the tolerance | |
| `reconcile_run` | threads' run time in ticks - threads' user and system ticks | never | beyond 2 ticks per thread | two kernel sources for the same time |
| `reconcile_process` | process ticks - sum of thread ticks | never | beyond 2 ticks per thread plus the ticks that passed while the threads were read | threads that ended take their time with them |
| `complete`, `same_process`, `counters_forward` | all samples there and readable; same container start, restart count and process start time; no counter went backwards | never | otherwise | |

The verdict is the worst grade. Exit code 0 OK, 1 WATCH, 3 UNKNOWN.

Only the first and last sample are compared for the cgroup, pressure and host
figures: a `missing` line in a middle sample does not change them.

## 5. What an operator can take from it

- `wait_share` and `threads_waiting` WATCH, the rest OK: the node's own
  threads compete for the cores. More cores help; a quota does not.
- `throttling` WATCH: the container has a CPU quota and hits it. Check why a
  quota was set before anything else. (Changing it is a configuration change
  to plan, not something this tool does.)
- `pressure_host` or `steal` WATCH while `pressure_cgroup` is low: the
  waiting comes from outside the container, from other work on the host or
  from the hypervisor.
- `cgroup_other` WATCH: something else runs inside the container; read the
  cgroup figures with that in mind.
- Everything OK: the CPU is not what limits the node in this window.

## 6. Limits

- Sampled once a minute: a burst and a quiet stretch inside one interval
  average out.
- Waiting time is counted when the wait ends, so a thread that is waiting at
  the moment of the last sample has not yet been charged for that wait.
- Threads that start and end between two samples are not seen at all.
- The grades say whether threads waited, not whether the node was slow.
  Consensus timing is a separate question.
- The limits are working values (section 4).
