# Which threads of postfiatd use the CPU: operator note

For postfiatd 1.0.9 on Linux. Every `file:line` below is a row of `refs.tsv`
and is checked by `check-refs.sh` against the tagged source (postfiatd v1.0.9,
Linux v7.0, glibc 2.39, gRPC v1.50.1). The kernel, glibc and gRPC tags are the
upstream ones; a distribution build can differ.

## 1. Where the names come from

`top -H`, `ps -L` and `/proc/PID/task/TID/comm` show one name per thread. The
kernel keeps 16 bytes for it, so 15 characters (`include/linux/sched.h:325`).

- postfiatd names a thread with `beast::setCurrentThreadName`, which stores the
  name and calls `pthread_setname_np` without looking at the result
  (`src/libxrpl/beast/core/CurrentThreadName.cpp:104`, `:125`, `:126`).
- glibc refuses a name of 16 bytes or more with `ERANGE` and changes nothing
  (`nptl/pthread_setname.c:37`, `:39`, `:40`). **A name longer than 15
  characters is therefore never shown; the thread keeps the name it had.**
  Three names in 1.0.9 are too long: `postfiatd: main <version>`
  (`src/xrpld/app/main/Main.cpp:347`, `:348`), `Resource::Manager`
  (`src/libxrpl/resource/ResourceManager.cpp:162`) and `doJob: <job>` whenever
  the job name has more than 8 characters (`src/xrpld/core/detail/Job.cpp:64`).
- A new thread starts as a copy of the thread that created it, name included
  (`kernel/fork.c:897`, called at `:920`). **A thread that never names itself,
  or whose name is refused, shows its creator's name.** This is why a node
  shows several threads called `postfiatd`, and can show a second `io svc #0`
  or extra `SHAMapStore` threads.

So a name tells you which part of the program a thread belongs to, not always
which thread it is. The thread id and its CPU figures tell same-named threads
apart.

## 2. The names

| Name shown | Named at | What it is |
| --- | --- | --- |
| `postfiatd` (thread id = process id) | `Main.cpp:347`, `:348` (refused, too long) | the main thread; keeps the program name |
| `postfiatd` (other ids) | not named, or `ResourceManager.cpp:162` (refused) | threads created by the main thread. Candidates in the source, each waking once a second: the uptime clock (`src/libxrpl/basics/UptimeClock.cpp:47`, `:55`), the seconds clock (`src/libxrpl/beast/clock/basic_seconds_clock.cpp:74`, `:94`) and the resource manager (`ResourceManager.cpp:167`). Which id is which cannot be told from `/proc` |
| `io svc #N` | `src/xrpld/app/main/BasicApp.cpp:32`, `:33` | runs the program's I/O service (`:34`): network reads and writes, timers, and everything posted to it. One thread on a machine with one core, or with two cores and the smallest node size; otherwise six, unless `[io_workers]` is set (`src/xrpld/app/main/Application.cpp:263`, `:264`, `:267`, `:277`) |
| `JobQueue` | `src/xrpld/core/detail/JobQueue.cpp:39`, `src/xrpld/core/detail/Workers.cpp:171`, `:212` | job queue workers. Unless `[workers]` is set, the count is 2 plus the number of cores (at most 4 counted), more only on large or huge nodes with 8 or more cores (`Application.cpp:322`). While a job runs the name becomes `doJob: <job>` only if that fits (`Job.cpp:64`); it is put back afterwards (`Workers.cpp:212`). A paused worker is `(JobQueue)` (`Workers.cpp:265`) |
| `db prefetch #N` | `src/xrpld/nodestore/detail/Database.cpp:61`, `:62` | node store read threads |
| `SHAMapStore` | `src/xrpld/app/misc/SHAMapStoreImp.cpp:291` | online delete and store rotation; started only when online delete is configured (`src/xrpld/app/misc/SHAMapStoreImp.h:239`) |
| `LoadManager` | `src/xrpld/app/main/LoadManager.cpp:105` | wakes once a second (`:114`, `:117`) and watches for a stalled server |
| `LedgerCleaner` | `src/xrpld/app/ledger/detail/LedgerCleaner.cpp:222` | repairs ledger history on request; normally idle |
| `postfiatd: grpc` | `src/xrpld/app/main/GRPCServer.cpp:603` | the gRPC request loop |
| `default-executo`, `resolver-execut`, `grpc_global_tim` | gRPC library: `src/core/lib/iomgr/executor.cc:380`, `:382`, `src/core/lib/iomgr/timer_manager.cc:92` | gRPC's own threads. gRPC cuts its names to 15 characters itself (`src/core/lib/gprpp/thd_posix.cc:123`, `:125`, `:127`). The build recipe pins `grpc/1.50.1` (`conanfile.py:27`); the version inside a given binary was not checked |

In the source but not seen on the sample node: `perflog`
(`src/xrpld/perflog/detail/PerfLogImp.cpp:264`), RocksDB threads
(`src/xrpld/nodestore/backend/RocksDBFactory.cpp:70`), `postfiatd: rpc`
(`Main.cpp:839`, the command-line client), and short-lived unnamed workers that
would show their creator's name (`include/xrpl/basics/TaggedCache.ipp:900`,
`src/xrpld/shamap/detail/SHAMapDelta.cpp:327`).

## 3. The counters

| File | Fields used | Meaning |
| --- | --- | --- |
| `/proc/PID/task/TID/stat` | 14, 15 | user and system CPU time of that thread, in clock ticks (`fs/proc/array.c:568`, `:598`, `:599`) |
| same | 22 | start time of the thread in ticks since boot (`fs/proc/array.c:606`); with the thread id it identifies one thread even if the id is reused |
| `/proc/PID/stat` | 14, 15 | the same for the whole process (`fs/proc/array.c:566`). It includes threads that have ended (`kernel/sched/cputime.c:346`, `:347`) as well as the live ones (`:351`) |
| `/proc/PID/task/TID/schedstat` | 1, 2, 3 | nanoseconds on a CPU, nanoseconds waiting for a CPU while ready to run, and number of turns on a CPU (`fs/proc/base.c:518`, `:519`, `:520`) |
| `/proc/PID/task/TID/status` | two lines | voluntary switches (the thread went to sleep or waited) and involuntary ones (it was taken off the CPU) (`fs/proc/array.c:400`, `:401`) |

## 4. How the tool counts, and its grades

`host-collect.sh` reads these files for every thread N times and prints them;
`threadcpu.py` works on the first and last sample.

- A thread is a (thread id, start time) pair. In both samples: last minus
  first. Not in the first sample: it began during the window, so its whole
  count is used. Not in the last: last sighting minus first, a lower bound.
  `life=` says which: `persistent`, `born`, `exited`, `transient`.
- The per-name table adds threads by the name each showed in most samples
  (the earliest on a tie). `names=` above 1 means the name changed.
- `share_pct` is the thread's part of all CPU time attributed to threads;
  `cpu_pct` is percent of one core over the window; `peak_pct` is the highest
  single interval; `wait_pct` is waiting divided by running plus waiting.
- `reconcile_ticks`: process CPU ticks minus the ticks attributed to threads.
  **The limits are this note's own, not kernel constants.** Each printed figure
  is cut to whole ticks, so a sum of thread figures can differ from the process
  figure by up to two ticks per thread; and the process file is read before
  and after the thread files, so the tolerance is 2 x (most threads in a
  sample) plus what the process counters moved during the first and last
  reads. Within it: OK. Above it with threads that ended in the window: WATCH
  (their last moments were not seen). Otherwise: OFF.
- `reconcile_run`: the threads' `schedstat` running time against their ticks,
  tolerance 2 x threads. OK or OFF.
- UNKNOWN: the file is incomplete or has an unreadable line, the container or
  process changed during the window, or a counter went backwards.

Exit code: 0 OK, 1 WATCH, 2 OFF, 3 UNKNOWN.

## 5. Limits

- Samples a minute apart miss threads that live for less than a minute; their
  CPU time shows only as the unattributed remainder.
- A thread's name at sampling time is what is recorded. A job worker that
  shows `doJob: ...` in most samples is grouped under that name.
- Ticks are 1/100 s on common builds; a thread that used less than a tick
  shows 0.00.
- The tool says which thread used the CPU, not which function. That needs a
  profiler, which this folder does not use.
- One run on one node is in `sample-run/REPORT.md`. Other nodes, loads and
  versions will differ.
