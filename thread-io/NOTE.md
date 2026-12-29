# Which threads of postfiatd read and write the disk: operator note

For postfiatd 1.0.9 on Linux. Every `file:line` below is a row of `refs.tsv`
and is checked by `check-refs.sh` against the tagged source (postfiatd v1.0.9,
Linux v7.0, NuDB 2.0.9). The kernel and NuDB tags are the upstream ones; a
distribution kernel or a packaged NuDB can differ. postfiatd takes `nudb/2.0.9`
from its package manager (`conanfile.py:29`); I did not compare that package
with the tag.

## 1. The seven counters

`/proc/PID/io` shows seven counters for a process, and `/proc/PID/task/TID/io`
shows the same seven for one thread (`Documentation/filesystems/proc.rst:1790`).

| Counter | What it counts | Reference |
| --- | --- | --- |
| `rchar` | bytes asked for with `read()` and `pread()`, whether or not the disk was touched | `proc.rst:1821`, `:1823` |
| `wchar` | bytes passed to `write()` and `pwrite()` | `proc.rst:1831` |
| `syscr` | number of read calls | `proc.rst:1838` |
| `syscw` | number of write calls | `proc.rst:1846` |
| `read_bytes` | bytes really fetched from the storage device | `proc.rst:1856`, `include/linux/task_io_accounting_ops.h:13` |
| `write_bytes` | bytes this task caused to be sent to the storage device, counted when the page is made dirty, not when it is written out | `proc.rst:1865`, `:1866`, `task_io_accounting_ops.h:27` |
| `cancelled_write_bytes` | dirty bytes that were thrown away before being written, for example when a file is deleted or cut short | `proc.rst:1873`, `:1876`, `task_io_accounting_ops.h:41` |

Two things follow.

- **`rchar` is not disk reading.** A read served from memory (the page cache)
  adds to `rchar` and adds nothing to `read_bytes`. On a node with enough
  memory `rchar` can be hundreds of times larger than `read_bytes`.
- **`write_bytes` is charged to the thread that made the page dirty**, in whole
  4 KiB pages, at the time of the `write()` call. The kernel writes the page to
  the device later, from its own threads. So `write_bytes` says who caused the
  write, and it can be larger than `wchar` when many small writes touch
  different pages.

The files can be read only by root or by the user the process runs as
(`fs/proc/base.c:3041`, mode `S_IRUSR` at `:3396` and `:3737`).

## 2. Why the threads do not add up to the process

The process file and the thread file come from the same function, called with
a different last argument (`fs/proc/base.c:3032`, `:3086`, `:3092`).

- For one thread it prints that thread's own counters (`fs/proc/base.c:3058`).
- For the process it starts from a stored total and adds every thread that is
  alive (`fs/proc/base.c:3052`, `:3054`).
- The stored total is where a thread's counters go when the thread exits
  (`kernel/exit.c:209`).
- A new thread starts with all seven counters at zero (`kernel/fork.c:2142`).

So at any moment:

    process total = sum of the threads alive now + everything done by threads that have exited

**Adding up the `task/*/io` files gives too little, by the work of every
thread that has exited since the process started.** On a postfiatd node that
is most of the writes (section 4). The difference is not an error; it is the
exited threads' share, and it is the only place their work can still be seen.

Reading the files is not one instant. The collector reads the process file,
then every thread, then the process file again. With `p` the first process
reading, `q` the second and `live` the sum of the threads, the exited total
lies between `p - live` and `q - live`. The tool prints both.

## 3. Which postfiatd threads do the I/O

What the source says:

- **Node store writes (NuDB).** A job-queue worker takes a batch of ledger
  nodes (`src/xrpld/nodestore/detail/BatchWriter.cpp:55`, `:105`, scheduled as a
  `jtWRITE` job at `src/xrpld/app/main/NodeStoreScheduler.cpp:34`) and hands
  each one to NuDB (`src/xrpld/nodestore/backend/NuDBFactory.cpp:280`, `:256`).
  NuDB only puts it in memory (`include/nudb/impl/basic_store.ipp:336`). The
  bytes are written to the data and key files about once a second by NuDB's
  own thread (`include/nudb/impl/context.ipp:77`, `:207`,
  `include/nudb/impl/basic_store.ipp:774`, `:649`, `:732`).
- **Each NuDB database has its own writer thread.** postfiatd keeps a
  `nudb::store` per backend and builds it without a shared context
  (`NuDBFactory.cpp:55`, `:396`), so the store starts a thread of its own
  (`include/nudb/basic_store.hpp:138`, `:140`, `include/nudb/impl/context.ipp:31`).
  NuDB does not name that thread. A new thread is a copy of its creator, name
  included (`kernel/fork.c:897`, `:920`), so it shows the name of the thread
  that created the backend.
- **Online delete creates and retires those threads.** The `SHAMapStore`
  thread (`src/xrpld/app/misc/SHAMapStoreImp.cpp:291`) rotates the node store
  when enough ledgers have passed (`:331`): it deletes old rows from the SQLite
  databases (`:344`, `:642`, `:656`), walks the newest ledger's state so nothing
  needed is lost (`:355`), makes a new backend (`:399`, `:539`) and swaps it in
  (`:409`). In the swap the writable database becomes the archive, the new one
  becomes writable and the old archive is dropped
  (`src/xrpld/nodestore/detail/DatabaseRotatingImp.cpp:63`, `:64`, `:66`, `:69`).
  **So a node with online delete always has two NuDB writer threads, both
  named `SHAMapStore`, and at every rotation one is born and one exits.** The
  one that exits takes its `write_bytes` into the exited total of section 2.
- **SQLite and the log.** Saving a validated ledger to SQLite is a job
  (`src/xrpld/app/ledger/Ledger.cpp:1053`, `:1005`), and so is the SQLite WAL
  checkpoint (`src/xrpld/core/detail/SociDB.cpp:253`, `:262`, `:279`). Job-queue
  workers are the threads named `JobQueue`
  (`src/xrpld/core/detail/Workers.cpp:171`, `:212`). A log line is written by
  whichever thread logs it, under a lock, and flushed line by line
  (`src/libxrpl/basics/Log.cpp:200`, `:201`, `:127`).
- **Reads.** The `db prefetch #N` threads fetch nodes from the node store
  (`src/xrpld/nodestore/detail/Database.cpp:62`, `:104`).

What that means for the names an operator sees:

| Thread name | I/O it does |
| --- | --- |
| `SHAMapStore`, the two youngest | NuDB writer threads: node store data and key files. The newer one belongs to the writable database |
| `SHAMapStore`, as old as the process | online delete: a burst of node store reads at each rotation, SQLite deletes |
| `JobQueue` | SQLite (ledger and transaction rows, checkpoints), most log lines, node store reads |
| `db prefetch #N` | node store reads only |
| `io svc #0` | little: some log lines |

The source shows which thread does which kind of work. It does not give the
split between SQLite and the log inside the `JobQueue` threads, and the
counters cannot give it either (section 7).

## 4. What one run showed

One 15-minute run on a testnet validator (2 CPUs, online delete on, process up
25.3 days). Full figures and the commands are in `sample-run/REPORT.md`.

- The process wrote 35.57 MB (`write_bytes`) in 900.7 s and 299 ledgers:
  118,962 bytes per ledger, about 3.4 GB a day. `read_bytes` was 0: every read
  (281.9 MB of `rchar`) came from memory.
- 63.31 % of the writes were made by the two NuDB writer threads, 32.08 % by
  the four `JobQueue` workers, 4.47 % by the long-lived `SHAMapStore` thread,
  0.14 % by `io svc #0`.
- A rotation fell inside the run. One writer thread exited and one was born,
  and the long-lived `SHAMapStore` thread read 192.5 MB (`rchar`) over the
  run, 68.28 % of all `rchar`, most of it in that minute (the whole process
  read 199.4 MB in that minute and 3.8 to 12.9 MB in every other). None of it
  came from the disk.
- The seven per-thread sums equalled the seven process figures exactly.
- Since the process started it has written 85.07 GB. The threads alive now
  account for 32.05 GB. **The other 53.02 GB, 62.33 %, was written by threads
  that have exited.** The writer thread that exited during the run had
  written 35.25 MB in its life; at one rotation about every 26 minutes for
  25.3 days that is about 50 GB, so the exited total is mostly retired NuDB
  writer threads. I did not account for the last 3 GB or so.

## 5. How the tool counts and grades

`threadio.py` works on the first and last sample of a run.

- A thread is identified by its id and its start time, so a reused id is a new
  thread. Thread delta = last seen value minus the value in the first sample;
  a thread first seen after the first sample is counted from zero (section 2).
- Shares are of the process figure for the window (`process` line), not of the
  sum of the threads.
- `reconcile`: for each counter, process delta minus the sum of thread deltas.
  The allowed difference is the read skew, `(q - p)` of the first sample plus
  `(q - p)` of the last. Inside it: OK. Above it with at least one thread that
  ended in the window: WATCH (that thread worked after it was last seen; the
  per-thread shares are then a little low). Anything else: OFF.
- `since_*` lines: the last sample as it stands, each live thread's share of
  the process total, and the exited total (`since_exited_lo`, `_hi`).
- `exited_growth_*`: how much the exited total grew during the run. It is the
  lifetime work of the threads that exited in the run, including what they did
  before the run started.
- `exited_remainder`: OFF if the live threads add up to more than the process.
- UNKNOWN: the run is incomplete, a line could not be read, the process or
  container changed, or a counter went backwards.

Exit code 0 OK, 1 WATCH, 2 OFF, 3 UNKNOWN. The grades say whether the
measurement can be trusted. They do not say whether the amount of I/O is
healthy; the kernel documents no such limits and this note sets none.

## 6. What to look at

- `read_bytes` near zero while `rchar` is large is the good case: the node
  store fits in memory. `read_bytes` growing steadily means the node reads from
  the disk; look at free memory before anything else.
- `write_bytes` per ledger and per day is the figure to use for disk wear and
  for a cloud volume's I/O budget. Take it from the process line, never from a
  sum of threads.
- A minute with far more `rchar` than the others, on the long-lived
  `SHAMapStore` thread, is a rotation. It is expected about every
  `online_delete` ledgers.
- More or fewer than two young `SHAMapStore` threads for more than a moment
  would be unusual. I have not seen it; it is what the source implies.
- `cancelled_write_bytes` was 0 after 25 days even though a NuDB database is
  deleted at every rotation: by then its pages have long been written out.

## 7. Limits

- The counters say which thread, not which file. The split between SQLite and
  the log inside `JobQueue` is not measured here.
- Threads that live for less than the sampling interval are seen only in the
  exited total.
- `write_bytes` is counted when a page is made dirty. A page made dirty twice
  before it is written out is counted twice, and memory-mapped writes are not
  in `wchar`.
- One node, one 15-minute run, one rotation. The shares will differ with load,
  history settings and node size.
- The name table in section 3 holds for a node with online delete. Without it
  there is one NuDB database, created at start, and its writer thread carries
  the name of the thread that started it.
