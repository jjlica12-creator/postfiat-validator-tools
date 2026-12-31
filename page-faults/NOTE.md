# Page faults of a postfiatd node, per thread: an operator note

Question: which threads of `postfiatd` take page faults, how many of them are
major (the thread had to wait for a read), and can the kernel's counters say
what the major faults were for?

Short answer: Linux counts page faults at four levels (thread, process,
cgroup, host). The thread and process levels count the same events and can be
reconciled almost exactly. The cgroup and host levels count slightly different
events, so they only bound the process from above. Counters can say whether
pages came back from swap during the window, but not which fault read which
file.

References are to Linux v7.0 (`torvalds/linux`), as `file:line`; every one is a
row of `refs.tsv` and is checked by `check-refs.sh`. The sample run's host
runs a distribution kernel (7.0.0-1018-aws), whose source was not compared
with the mainline tag. Earlier tools in this repository cover neighbouring
questions: `../swap-activity` (swap counters and the process's major fault
rate), `../thread-cpu` and `../cpu-wait` (CPU time and run-queue waiting per
thread, and what the thread names mean), `../page-cache` (which files are
resident). This one attributes faults to threads and reconciles the four
levels.

## 1. Where a page fault is counted

All four levels are fed from one function, `mm_account_fault()`
(`mm/memory.c:6473`), called at the end of `handle_mm_fault()`
(`mm/memory.c:6650`), plus two places that note "this one needs I/O".

| Level | Where to read it | Counter | Counted when |
| --- | --- | --- | --- |
| thread | `/proc/PID/task/TID/stat` fields 10 and 12 | `min_flt`, `maj_flt` of the task (`fs/proc/array.c:569-570`, printed at `594` and `596`; field names in `Documentation/filesystems/proc.rst:334-337`) | a fault completes successfully: `current->maj_flt++` or `current->min_flt++` (`mm/memory.c:6508`, `6510`) |
| process | `/proc/PID/stat` fields 10 and 12 | the counters of threads that have exited (`sig->min_flt`, `fs/proc/array.c:552-553`) plus every live thread's (`557-558`) | same events; a thread's counters are added to the process's when it exits (`kernel/exit.c:203-204`) |
| cgroup | `memory.stat`: `pgfault`, `pgmajfault` | events of the memory cgroup that owns the address space (`include/linux/memcontrol.h:975`, `984`; listed in `mm/memcontrol.c:439`, `454-455`; documented in `cgroup-v2.rst:1698-1702`) | `pgfault`: every fault that is not sent back for a retry, failed ones included (`mm/memory.c:6479`, `6485`, `6488-6489`). `pgmajfault`: at the moment a read is found necessary (below) |
| host | `/proc/vmstat`: `pgfault`, `pgmajfault` | per-CPU event counters summed over the online CPUs when the file is read (`mm/vmstat.c:113`, `1317-1318`, `1916`) | the same two places as the cgroup, for every process on the host |

`/proc/PID/task/TID/stat` and `/proc/PID/stat` come from the same function
with a flag that says "whole process" (`fs/proc/array.c:466`, `668`, `674`).
Fields 11 and 13 (`cmin_flt`, `cmaj_flt`, `fs/proc/array.c:543`, `595`, `597`)
are faults of waited-for child processes (`kernel/exit.c:1239`); a thread is
not a child, so they stay out of this tool.

A new thread starts at zero: `tsk->min_flt = tsk->maj_flt = 0`
(`kernel/fork.c:1560`). The tool uses this for threads that appear during the
window: their whole counter was made inside it.

## 2. "Major" does not mean the same thing at every level

- Thread and process: a fault is major when its final, successful pass
  returned `VM_FAULT_MAJOR` ("Page read from storage",
  `include/linux/mm_types.h:1601`) **or** it had to be retried
  (`FAULT_FLAG_TRIED`, `include/linux/mm_types.h:1700`): `mm/memory.c:6502`,
  `6505`. A retry happens, for example, when the page is in the page cache but
  locked and the fault lets go of the address-space lock to wait for it
  (`mm/filemap.c:3253`, `3271`).
- Cgroup and host: `pgmajfault` is counted where the kernel finds that it has
  to read: a file page that is not in the page cache at all
  (`mm/filemap.c:3550-3552`) or a page that must come from the swap area
  (`mm/memory.c:4818`, `4821`).

So a thread's `majflt` can be larger than the `pgmajfault` it caused (retried
faults that needed no read) or smaller (a fault that started a read and then
failed is not charged to the thread: `mm/memory.c:6492`). The tool prints both
and does not grade the difference.

## 3. How the levels relate

- **Thread to process (R1).** Process counter = live threads + exited
  threads. The collector reads the process counter before (`p`) and after
  (`q`) the thread list, so for every sample the exited-thread part lies
  between `p - sum(threads)` and `q - sum(threads)`. That part can only grow,
  and between the first and the last sample it must grow by at least the
  last-seen counters of the threads that were seen and then disappeared.
- **Process to cgroup (R2).** The cgroup's `pgfault` also counts failed
  faults, the other processes of the cgroup (anything started with
  `docker exec`, a second process in the container) and faults another process
  takes on the node's memory, which go to that process's own thread counters
  because the kernel charges `current` (`mm/memory.c:6513`). So process faults
  ≤ cgroup `pgfault`, never the other way round, except for staleness: a
  reader of `memory.stat` flushes only when more than `MEMCG_CHARGE_BATCH` (64,
  `include/linux/memcontrol.h:332`) updates per CPU are pending
  (`mm/memcontrol.c:551-552`, `564`, `606`), and a timer flushes every two
  seconds (`mm/memcontrol.c:559`). The tool allows 64 × CPUs.
- **Cgroup to host (R3, R4).** Host `pgfault` and `pgmajfault` are counted
  next to the cgroup's in the same statements, for every process, so cgroup ≤
  host with the same allowance.

## 4. What the other cgroup counters add

| `memory.stat` key | Meaning | Use here |
| --- | --- | --- |
| `pswpin` | pages read back from swap (`cgroup-v2.rst:1662-1663`, `mm/memcontrol.c:444`, counted in `mm/page_io.c:587`) | 0 over the window: no major fault read from a swap device |
| `workingset_refault_anon` | anonymous pages that came back after being evicted (`cgroup-v2.rst:1638-1639`, `mm/memcontrol.c:1391`, `mm/swap_state.c:523`) | second sign of swap-in |
| `workingset_refault_file` | file pages read again after being evicted (`cgroup-v2.rst:1641-1642`, `mm/memcontrol.c:1392`, `mm/workingset.c:526`, `564`, `mm/filemap.c:981`) | shown, not graded: it also counts pages brought back by `read()` and readahead, not only by faults |
| `thp_fault_alloc` | huge pages allocated to satisfy a fault (`cgroup-v2.rst:1737`, `mm/memcontrol.c:471`, `mm/huge_memory.c:1318`, `1320`) | shown: one such fault maps 512 small pages, so few faults can mean much memory |

The same names exist host-wide in `/proc/vmstat` (`mm/vmstat.c:1232-1233`,
`1302`, `1397`). The values in `memory.stat` are printed from the cgroup's
event array (`mm/memcontrol.c:1535`).

The tool's `cause` line: `none` (no major fault at process or cgroup level),
`file_only` (`pswpin` and `workingset_refault_anon` did not move, so nothing
came back from swap), `swap_seen` (one of them moved; file reads may have
happened as well) or `unknown` (a needed counter is missing on this kernel).

## 5. What the collector reads

`host-collect.sh` takes N samples (16, a minute apart, by default). Per sample:
the process's `stat` (`p`), every thread's `stat` and `comm` (`t`; `gone` when
the thread exits while it is being read), the process's `stat` again with a
timestamp (`q`), six keys of the container cgroup's `memory.stat` (`cg`; a key
the kernel does not have is printed as `-`), the number of processes in the
cgroup (`cgn`), the same six keys of `/proc/vmstat` (`vm`) and the validated
ledger number from one `server_info` call (`led`). Before and after, the
container's `StartedAt` and `RestartCount`. It prints to stdout, uses no
here-document and no temporary file, and prints no host name, address, key or
cgroup path.

## 6. How the tool counts and grades

A thread is identified by its id and start time. `full`: in the first and the
last sample (last − first). `appeared`: not in the first, in the last (its
whole counter). `vanished`: in the first, not in the last (last seen − first,
a lower bound). `passing`: in neither (its last seen counter, a lower bound).
Process figures use the `q` lines. `unattributed` is the process's increase
minus the threads' sum: faults of threads after they were last seen, and of
threads that lived between two samples.

| Check | OK when | Otherwise | Why this limit |
| --- | --- | --- | --- |
| `input` | begin and end lines, no unreadable line, 2+ samples each with `p`, `q` and threads | UNKNOWN, and nothing else is computed | a cut-off file gives wrong differences |
| `container_unchanged` | same `StartedAt` and `RestartCount` before and after, same process start time in every sample | UNKNOWN | counters restart with the process |
| `counters_monotonic` | no thread, process, cgroup or host counter falls, and `q` ≥ `p` | UNKNOWN | these counters only count up |
| `thread_process_min`, `thread_process_maj` | R1 holds | WATCH; UNKNOWN when a `gone` line means a thread list was incomplete | section 3 |
| `coverage` | unattributed below 5 % of the process's faults | WATCH | this tool's working value: above it the per-thread shares are not the whole picture |
| `process_cgroup` | process faults ≤ cgroup `pgfault` + 64 × CPUs | WATCH; UNKNOWN without the cgroup counter | R2 |
| `cgroup_host_pgfault`, `cgroup_host_pgmajfault` | cgroup ≤ host + 64 × CPUs | WATCH; UNKNOWN when either is missing | R3, R4 |
| `major_rate` | under 10 major faults a second for the process | WATCH from 10, ALERT from 100 | the same working values as `../swap-activity` (`proc_majflt_rate`) |
| `swap_in` | cgroup `pswpin` did not move | WATCH; UNKNOWN without the counter (added to `memory.stat` in v6.15) | any read-back from swap in the window is worth a look with `../swap-activity` |

Verdict: the worst grade, in the order OK, WATCH, UNKNOWN, ALERT. Exit code 0
OK, 1 WATCH, 2 ALERT, 3 UNKNOWN. The limits are this tool's own working
values, not kernel or postfiatd constants.

## 7. What the counters cannot tell

- Which file or which address a fault was for, or how long it waited. That
  needs tracing (`perf`, eBPF), which this tool does not use.
- Whether a major fault at thread level did any read at all (section 2).
- How many of the cgroup's `workingset_refault_file` pages were faults.
- Anything about a thread between its last sample and its exit, or about a
  thread that lived between two samples; both end up in `unattributed`.
- Thread names repeat (four `JobQueue` workers); the per-name line is a sum.
- With zswap, pages can come back from compressed memory without `pswpin`
  moving; `workingset_refault_anon` is checked as well for that reason, but
  the zswap counters themselves are not read.

## 8. Limits

One sample a minute: a burst inside an interval is averaged. The reads of one
sample are not simultaneous (process, threads, process, cgroup, host, in that
order, a few milliseconds in all), so the reconciliations hold up to the
faults taken in between, on top of the stated allowance. The cgroup figures
cover every process in the container, not only the node. Grades say whether
counters are consistent and whether major faults are frequent; they do not say
the node is slow.
