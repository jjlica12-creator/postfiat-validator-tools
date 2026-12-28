# Is swap hurting my validator? An operator note

A node whose memory has grown past the host's RAM ends up with a large `VmSwap`.
That number alone says nothing about speed. Swap costs time only when a page that
was written out is needed again and has to be read back while a thread waits.
This note says which counters show that, how they relate, and which limits
`swapwatch.py` grades them against. References are `file:line` at the tag given in
`refs.tsv`; `check-refs.sh` checks each one.

## 1. The counters

| Where | Counter | Meaning | Shows |
| --- | --- | --- | --- |
| `/proc/vmstat` | `pswpin` | pages read from swap, whole host (`mm/page_io.c:589`, v6.12) | read-back |
| `/proc/vmstat` | `pswpout` | pages written to swap (`mm/page_io.c:301`) | write only |
| `/proc/vmstat` | `pgmajfault` | page faults that had to wait for a read, swap or file | read-back, mixed |
| `/proc/vmstat` | `workingset_refault_anon` | anonymous pages that came back soon after being evicted (`cgroup-v2.rst:1533-1534`) | read-back of pages still in use |
| cgroup `memory.stat` | `pswpin`, `pswpout`, `pgmajfault`, `workingset_refault_anon` | the same, for the container only (`cgroup-v2.rst:1584-1585`; `pswpin`/`pswpout` are listed from v6.15, lines 1569 and 1572) | as above |
| cgroup `memory.swap.current` | bytes of swap the container uses (`cgroup-v2.rst:1683-1687`) | level |
| `/proc/PID/stat` | field 12 `maj_flt`, field 10 `min_flt` (`proc.rst:343-345`) | major faults of the node process | read-back, mixed |
| `/proc/PID/status` | `VmSwap` (`proc.rst:278`), `VmRSS` | swapped and resident size of the process | level |
| `/proc/pressure/memory`, cgroup `memory.pressure` | `some` and `full` `total=` in microseconds (`psi.rst:45-48`, `62-63`; `cgroup-v2.rst:1781-1784`) | time tasks really waited for memory | cost |
| sysstat | `pswpin/s`, `pswpout/s` (`sar -W`), `majflt/s` (`sar -B`) (`man/sar.in:1539-1542`, `145-146`) | the vmstat counters as rates per interval | history |

Three points decide how to read them.

- **Written is not read.** `pswpout` and a large `VmSwap` only say that memory was
  pushed out. If `pswpin` and `workingset_refault_anon` stay near zero, the pages
  are cold and cost nothing.
- **`pswpin` can overstate, major faults are mixed.** One read from swap brings in
  up to 2^`page-cluster` pages (`vm.rst:830-831`), so `pswpin` also counts
  neighbours nobody asked for. Major faults count file reads (program code, mapped
  files) as well as swap. Neither is a clean count of "the node waited for swap".
- **Pressure is the cost.** The `some` line is the share of time at least one task
  was stalled on memory, `full` the share in which all were. The `total=` field
  is a running sum in microseconds, so the difference of two reads over a window
  is exact, where `avg10`/`avg60` hide short spikes.

## 2. How host, cgroup and process figures relate

The host counts everything, the container's cgroup counts its own tasks, and the
process is one task group inside the cgroup. Over the same window:

- R1 cgroup `pswpin` ≤ host `pswpin`; R2 cgroup `pgmajfault` ≤ host `pgmajfault`
- R3 process `maj_flt` ≤ cgroup `pgmajfault`; R4 cgroup refaults ≤ host refaults
- R5 process `VmSwap` ≤ cgroup swap; R6 cgroup swap ≤ host swap used (`SwapTotal − SwapFree`)

The tool prints each row as OK, VIOLATED or UNKNOWN. The three files of one sample
are read one after another, not at one instant, so a row can be off by a few
events at the edges of the window. A VIOLATED row is printed and does not change
a grade; a large violation means the wrong process or cgroup was read.

## 3. Limits

The kernel and sysstat documents define the counters and give no limits. The
limits below are this note's own, chosen from two assumptions that an operator
should check against their own storage: a read from swap blocks one thread for
about a millisecond, and a ledger round lasts about 3 seconds.

| Check | Value | WATCH | HIGH | Why |
| --- | --- | --- | --- | --- |
| `swapin_rate` | host `pswpin` per second over the window | ≥ 10 | ≥ 100 | at about 1 ms a read: up to 1 % and 10 % of one thread |
| `swapout_rate` | host `pswpout` per second | ≥ 100 | ≥ 1000 | 0.4 and 4 MB a second still being pushed out |
| `proc_majflt_rate` | process major faults per second | ≥ 10 | ≥ 100 | as `swapin_rate`, for the node alone |
| `cg_refault_anon_rate` | cgroup anonymous refaults per second | ≥ 10 | ≥ 100 | pages in use are being evicted |
| `psi_mem_some_pct` | host memory `some` stall, % of the window | ≥ 1 | ≥ 10 | measured time lost |
| `psi_mem_full_pct` | host memory `full` stall, % of the window | ≥ 0.5 | ≥ 5 | all tasks stalled at once |
| `stall_ms_per_ledger` | `some` stall per validated ledger | ≥ 30 ms | ≥ 300 ms | 1 % and 10 % of a 3 s round |
| `swap_free_pct` | `SwapFree` / `SwapTotal` at the last sample | < 25 | < 10 | room left before the kernel must kill |
| `hist_swapin_max` | largest `pswpin/s` interval in the sysstat history | ≥ 10 | ≥ 100 | was it ever read back hard |
| `hist_majflt_max` | largest `majflt/s` interval in the history | ≥ 10 | ≥ 100 | same, for major faults (swap or file) |

A value that cannot be computed grades UNKNOWN, never OK: a counter missing from
the first or last sample, a counter that went backwards, fewer than two samples,
sample times that do not advance, a ledger that did not move, no swap configured,
or an empty history. Overall is HIGH if any check is HIGH, else UNKNOWN if any is
UNKNOWN, else WATCH, else OK (exit codes 2, 3, 1, 0).

## 4. Reading a result

1. `psi_mem_some_pct` and `stall_ms_per_ledger` OK: the node is not losing time
   to memory, whatever `VmSwap` says.
2. `swapin_rate` or `cg_refault_anon_rate` at WATCH with pressure still OK: swap
   is being read back but cheaply; look at the history for bursts.
3. `swapout_rate` high with swap-in low: memory is still growing into swap. Not a
   speed problem yet; watch `swap_free_pct`.
4. Pressure at WATCH or HIGH: the node waits for memory. That is the case for
   more RAM or a planned restart, which are the operator's decisions; nothing
   here changes the host.

## 5. What this does not show

It does not say which pages are cold (that needs per-mapping data), it does not
time a single swap read, and it cannot tell a major fault on swap from one on a
file. Rates are means over the window: a burst shorter than the window shows only
in the pressure totals and in the history's interval maxima.
