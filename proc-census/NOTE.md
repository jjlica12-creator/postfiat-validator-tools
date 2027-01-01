# What else runs in a validator's container: operator note

A validator container is meant to run one process, the node. In practice other
processes come and go in the same cgroup: helpers the image starts (for example
`cron`), and commands that monitoring starts inside the container from outside
(`docker exec ... curl` for a health check). They use the container's CPU and
memory allowance, they show up in the cgroup's counters, and they are easy to
mistake for the node's own work. This note says how to list them with files the
kernel already provides, and what such a list can and cannot prove.

Every kernel statement below names a source line as `path:line`. Each of them is
a row of `refs.tsv` (Linux v7.0), and `check-refs.sh` fetches the files and
checks that the text is on that line. The self-test checks that every
`path:line` in this note is a row of `refs.tsv`.

## 1. Where the figures come from

**Which processes are in the cgroup: `cgroup.procs`.** The file lists the PID of
each process (thread-group leader) in the cgroup (`kernel/cgroup/cgroup.c:5437`,
`kernel/cgroup/cgroup.c:5275`, `kernel/cgroup/cgroup.c:5120`). It is not sorted,
and a PID can repeat if it was reused while the file was read
(`kernel/cgroup/cgroup.c:333`). It is a snapshot: a process that starts and ends
between two reads is never listed. Read from the host, the PIDs are the host's.

**How many tasks: `pids.current` and `pids.peak`.** `pids.current` is the number
of tasks (threads count) in the cgroup now (`kernel/cgroup/pids.c:345`); every
fork into the cgroup is charged (`kernel/cgroup/pids.c:273`,
`kernel/cgroup/pids.c:279`). `pids.peak` is the highest value the counter has
had since the cgroup was made (`kernel/cgroup/pids.c:353`,
`kernel/cgroup/pids.c:358`, `kernel/cgroup/pids.c:102`). A `pids.peak` that does
not move during a run says that no more tasks existed at once than at some
earlier time. It does not say that nothing started.

**CPU time of the cgroup: `cpu.stat`.** `usage_usec` is the run time of all tasks
while they were in the cgroup, in microseconds (`kernel/cgroup/cgroup.c:5502`,
`kernel/cgroup/rstat.c:713`, `kernel/cgroup/rstat.c:729`,
`kernel/cgroup/rstat.c:734`).

**Page faults of the cgroup: `memory.stat`.** `pgfault` and `pgmajfault` are
among the events printed there (`mm/memcontrol.c:439`, `mm/memcontrol.c:454`,
`mm/memcontrol.c:455`, `mm/memcontrol.c:1534`). The kernel adds one to `pgfault`
of the faulting process's cgroup for every fault that is not a retry
(`mm/memory.c:6473`, `mm/memory.c:6489`), failed faults included; the task's own
`min_flt` or `maj_flt` is raised a few lines later, for successful faults only
(`mm/memory.c:6508`, `mm/memory.c:6510`). So for one process that stays in one
cgroup, the cgroup's `pgfault` is at least the process's minor plus major
faults.

**One process: `/proc/PID/stat`.** Written by `do_task_stat`
(`fs/proc/array.c:466`, `fs/proc/base.c:3338`). Used here: the name
(`fs/proc/array.c:585`), the parent's PID (`fs/proc/array.c:588`), minor and
major faults (`fs/proc/array.c:594`, `fs/proc/array.c:596`), user and system
time in clock ticks (`fs/proc/array.c:598`, `fs/proc/array.c:599`), the number
of threads (`fs/proc/array.c:604`) and the start time in ticks since boot
(`fs/proc/array.c:606`). For a process these are sums over its threads
(`fs/proc/array.c:557`, `fs/proc/array.c:566`). A process keeps its counters
when it executes another program; only its name changes
(`fs/exec.c:1091`, `fs/exec.c:1238`). A command started by the container runtime
can therefore first be seen under the runtime's helper name, and its counters
cover its whole life, including what it did before it was moved into the
cgroup.

**Children that have ended: the `c` fields of the parent.** `cminflt`,
`cmajflt`, `cutime` and `cstime` (`fs/proc/array.c:595`, `fs/proc/array.c:597`,
`fs/proc/array.c:600`, `fs/proc/array.c:601`, read at `fs/proc/array.c:543`,
`fs/proc/array.c:545`) grow when the parent waits for a dead child
(`kernel/exit.c:1173`): the child's own counters and those of the child's waited
children are added (`kernel/exit.c:1236`, `kernel/exit.c:1237`,
`kernel/exit.c:1239`, `kernel/exit.c:1240`, `kernel/exit.c:1241`). This is the
one source that does not depend on catching a short process alive: whatever a
parent waited for is in its `c` fields, however short the child's life. The
parent of a command started with `docker exec` is the container's shim, which is
outside the cgroup; the collector reads the shim as "the node's parent".

**Other inputs.** The name alone of the parent (`fs/proc/base.c:1750`,
`fs/proc/base.c:3333`). The number of arguments, counted as NUL bytes of
`/proc/PID/cmdline` (`fs/proc/base.c:291`, `fs/proc/base.c:3337`); the text is
dropped at once, because arguments can hold tokens or passwords. The host's
uptime (`fs/proc/uptime.c:12`, `fs/proc/uptime.c:28`), to know how old a process
was when first seen. The host's count of forks, `processes` in `/proc/stat`
(`fs/proc/stat.c:176`, `kernel/fork.c:2456`): every fork on the host, threads
included, so only an upper limit.

## 2. What the collector prints

`host-collect.py` reads `cgroup.procs` every 0.1 s for 900 s. Lines:

| Line | Meaning |
| --- | --- |
| `@begin`, `@container before/after`, `@polls`, `@end` | settings; the container's StartedAt and RestartCount before and after; number of polls, largest gap between two polls, gaps over twice the interval (`late`), failed reads |
| `c` | cgroup counters at the start, every 60 s and at the end: `pids.current`, `pids.peak`, `usage_usec`, `pgfault`, `pgmajfault`, host forks |
| `n`, `h` | the node's and the shim's `/proc/PID/stat` counters at the same moments |
| `+` | a process other than the node seen for the first time: PID, name, parent's name, whether the parent is the node, another process of the cgroup (`in`) or outside (`out`), number of arguments, start tick, uptime tick, `pre=1` if it was there at the first poll, and its counters at that moment |
| `x` | its name changed (it executed another program) |
| `-` | it was not listed any more: the time of the poll that missed it, the number of polls that saw it, the last counters read and when they were read (`read_ns`) |
| `=` | it was still there at the end |
| `g` | a PID was listed but its `stat` could not be read (it ended between the two reads) |

A process is identified by PID and start tick, so a reused PID is a new process.

## 3. What the tool works out

- **Window**: first to last `c` line.
- **Per process**: CPU ticks = user + system; faults = minor + major. For a
  process that started in the window these are its totals at the last read; for
  one that was there before (`pre=1`), last minus first. Lifetime of a process
  that started and ended in the window: its age when first seen (uptime tick
  minus start tick) plus the time it was seen. Two bounds are given, because it
  ended somewhere between the last poll that saw it (`life_lo_ms`) and the poll
  that missed it (`life_hi_ms`). The median of a name's lifetimes is the lower
  middle value.
- **Per name** (the last name a process had): how many, starts per minute, polls
  that saw it, lifetimes, CPU ticks, faults.
- **Per interval** between two `c` lines: starts; cgroup CPU and faults; the
  node's; those of the processes that started in the interval (each counted
  whole in the interval of its first sighting); and the remainder.
- **Reconciliation over the window**: cgroup = node + other processes seen +
  remainder, for CPU time, page faults and major faults.
- **Reaped**: what the shim, the node and the processes seen collected from
  children they waited for in the window.
- **Cover**: the ended, outside-started processes seen, against what the shim
  collected.
- **Bound**: see section 5.

Eight checks, each OK, WARN, FAIL or UNKNOWN. A check whose input is missing is
UNKNOWN, never OK. The verdict is the worst grade (FAIL over UNKNOWN over WARN
over OK). Exit code 0 for OK or WARN, 1 FAIL, 2 UNKNOWN.

| Check | OK when | Otherwise |
| --- | --- | --- |
| `container_unchanged` | StartedAt and RestartCount equal before and after | FAIL if they differ; UNKNOWN if a line is missing |
| `polling` | no gap over twice the interval, no failed read | WARN; UNKNOWN without the `@polls` line |
| `resolved` | every process seen has exactly one end line | FAIL; UNKNOWN if there is nothing to judge |
| `cpu_recon` | remainder within 5 % of the cgroup's CPU time, either sign | WARN; UNKNOWN if a figure is missing |
| `fault_recon` | remainder within 5 % of the cgroup's page faults, either sign | WARN; UNKNOWN if a figure is missing |
| `missed_bound` | no interval without a start has a fault remainder as large as the smallest process seen | WARN; UNKNOWN without such an interval, without a started process, or with a figure missing |
| `shim_cover` | faults of the ended outside-started processes seen do not exceed what the shim collected | WARN; UNKNOWN without the shim's counters |
| `pids_peak` | `pids.peak` did not move | WARN; UNKNOWN if it is missing |

## 4. Reading the remainder

The remainder is what the cgroup counted and no process seen accounts for. It
has four sources, and the tool cannot tell them apart:

1. processes that started and ended between two polls (never seen);
2. what a seen process did after its counters were last read (up to one poll
   interval of its life, the end of it);
3. rounding: process CPU time is in clock ticks (10 ms at 100 Hz), the cgroup's
   in microseconds; the counter lines are read one after another, not at one
   instant;
4. faults that failed (section 1) and anything the kernel charges to the cgroup
   without a process of it faulting.

It can be negative: a process's counters cover its whole life, the cgroup's only
the part after the process joined (section 1). A command started with
`docker exec` begins outside the cgroup, so its counters at the last read can
exceed what the cgroup counted for it.

## 5. What polling can miss, and the bounds

A process that lives less than the largest gap between two polls (`max_gap_ms`)
can be missed entirely. Three figures bound that:

- **Intervals without a start.** If a command of the kind seen had run unseen in
  such an interval, the interval's fault remainder would be about that command's
  fault count. `quiet_max_rem_faults` against `smallest_started_faults` is the
  `missed_bound` check. It covers only intervals without a start, and only
  processes at least as costly as the smallest one seen.
- **The shim's `c` fields** hold everything it waited for, seen or not. If the
  processes seen account for a steady share of it from run to run, nothing of
  that kind is being missed. The share is not 100 %: the shim also waits for the
  runtime's own helper processes.
- **`single_poll`**: how many ended processes were seen in one poll only. A
  high share means lifetimes are close to the poll interval and misses are
  likely.

## 6. Limits

- A poll is a snapshot; see section 5.
- Names can be set by the process itself and say nothing certain about what it
  is. Arguments are not recorded on purpose, so two different `curl` calls look
  the same.
- Counters of a process cover its whole life, not its time in the cgroup.
- Threads of the node are not listed (they are not processes); see the
  thread-cpu and page-faults tools of this repository for those.
- Only the container's own cgroup is read, not child cgroups inside it.
- The 5 % limits are a choice, not a kernel fact.
- One run describes 15 minutes. A job that runs hourly or daily inside the
  container is only seen if the window covers it; the `c` fields of a long-lived
  parent (for example `cron`) since its start show that such jobs exist.
- A live run cannot be replayed by a reader: it rests on the published raw
  samples and on the hash the host printed.
