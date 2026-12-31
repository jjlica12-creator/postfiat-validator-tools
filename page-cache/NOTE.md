# Which of a validator's files are in the page cache: operator note

Question: which of my validator's files does the kernel hold in memory (the page
cache), how much of the host's file cache belongs to the node, and does that
change over a short window? For a postfiatd 1.0.9 node in Docker on Linux.

"R12" below means row 12 of [`refs.tsv`](refs.tsv) (the header line is not
counted): a tag, a repository, a file, a line number and the text on that line.
`check-refs.sh` fetches each file at its tag and checks the text is on that
line. Sources: Linux v7.0, util-linux v2.39.3 and v2.40, postfiatd v1.0.9,
NuDB 2.0.9, SQLite 3.49.1. Where a sentence is my reading and was not measured,
it says so.

## 1. Two ways to ask the kernel about one file

**mincore** (R23, R27) answers for a memory mapping: one byte per page, bit 0 set
when the page is in memory (R24, R25). To ask about a file you must map it first.
`fincore` up to util-linux 2.39 does exactly that: it opens the file read-only
(R58), maps it in windows of 32,768 pages (R56, R57), calls mincore on each
window (R55) and counts the set bits (R59); the result is its PAGES column (R60).
The caller must own the file or be able to write it (R26).

**cachestat** (R1, R2; Linux 6.5 and later; system call 451 on every
architecture, R21, R22) answers for an open file without mapping it. For a byte
range, or to the end of the file when the length is 0 (R11, R20), it returns five
page counts (R18, R19):

| field | counted when | row |
| --- | --- | --- |
| cache | a page of the file is in the page cache | R3 |
| dirty | ... and is marked dirty (changed, not yet written) | R4 |
| writeback | ... and is being written to disk now | R5 |
| evicted | the slot holds a shadow entry: the page was in the cache and was pushed out | R6, R9, R51 |
| recently evicted | ... and so recently that reading it again would count as a refault | R7, R8, R10, R52 |

The same permission rule applies (R13, R14), hugetlbfs files are refused (R16),
and the kernel says the numbers can be stale by the time they are returned
(R12). `fincore` from util-linux 2.40 on calls cachestat first (R61, R62) and
falls back to mincore only when the call does not exist (R63).

`evicted` is a count of shadow entries now present, not a counter that only
grows. My reading, not measured: the kernel also reclaims shadow entries, so the
figure can go down without anything being read back.

Neither call reads file content, and neither tells you which process or cgroup
is charged for a page.

## 2. The overlay trap

cachestat looks at the page tree of the file it is handed (R15). A file of a
container image is reached through an overlay filesystem, and an overlay file
keeps no pages of its own: the data lives in a file of one of the image layers,
which overlayfs opens behind it (R50) and which is what actually gets mapped
(R47, R48, R49). So mincore on a mapping sees the layer file's pages (R25), and
cachestat on the overlay path sees none.

Measured on the sample host (`sample-run/overlay-check.txt`): the node's program
file, asked through the container's path, has 0 pages cached; the same file asked
through its layer file has 2,630. Consequence, from the sources and not run
(fincore is not on that host): fincore 2.40 or later, pointed at a file inside a
container's overlay mount, would print 0 for a file that is in memory.

The collector therefore reads `/proc/PID/mountinfo`, and for a file on an overlay
mount it searches the layer directories (upper first, then each lower layer) and
asks about the layer file (`via=upper` or `via=lowerN`). A data volume or bind
mount is not an overlay and is asked directly (`via=direct`).

## 3. The cgroup's figures, and why the sums need not match

`memory.stat` of the container's cgroup gives, in bytes:

- `file`: memory used to cache filesystem data, including tmpfs and shared
  memory (R28, R29). `shmem` is that swap-backed part (R30). The tool uses
  `file - shmem` as "the cgroup's file cache".
- `file_mapped`, `file_dirty`, `file_writeback` (R31, R32, R33).
- `inactive_file`, `active_file`: list sizes of the reclaim code; the kernel
  documentation warns they need not add up to `file` (R34, R35). The tool prints
  them and does not add them.
- `workingset_refault_file`: file pages that were pushed out and read back
  (R36, R53). This one is a counter.

A page is charged when it is added to the cache (R17), to the cgroup that
brought it in, and stays charged there until it is released (R37). Between
cgroups that share a file the outcome is not predictable (R38). So the per-file
counts and the cgroup figure answer different questions:

- a page of one of the node's files that something else read or wrote first (a
  log rotation job on the host, a backup, `cat`) is in that file's count and in
  another cgroup's figure;
- a page of a file the collector does not list (a deleted file, a configuration
  file, a file of another process in the same cgroup) is in the cgroup's figure
  and in no file's count.

The tool therefore keeps two sums per sample. `held` is the pages of files the
node process has open or mapped. `listed` adds the other regular files in the
same directories (rotated logs, for example). The check `reconcile` passes when
the cgroup's file cache lies between them with 10 % slack: `held <= 1.10 x
cgroup` and `listed >= 0.90 x cgroup`, in every sample. `cover_lo_pct` and
`cover_hi_pct` are the two sums as a share of the cgroup figure.

## 4. The host's figures

In `/proc/meminfo`, `Cached` is all file pages minus the swap cache minus
`Buffers` (R39, R40); it includes tmpfs and shared memory (R43, R44, R42).
`Buffers` is the cache of raw block devices (R41, R45). The tool uses
`Cached + Buffers - Shmem` as "the host's file cache", in pages, and prints the
cgroup's file cache as a share of it (`node_of_host_pct`). `Dirty` is memory
waiting to be written (R46).

## 5. Which files the node keeps open

- `debug.log`, opened for appending (R64) and reopened when rotated (R65).
- SQLite databases `ledger.db`, `transaction.db`, `wallet.db` (R69, R70, R71;
  SQLite 3.49.1, R76) in WAL mode (R66): each busy one has a `-wal` file, cut
  back to 1,582,080 bytes after a checkpoint (R67, R68, R81), and a 32 KiB `-shm`
  file that is mapped (R82).
- The node store (NuDB 2.0.9, R75): `nudb.dat`, `nudb.key`, `nudb.log` per
  directory (R72, R73, R74, R77, R78, R79, R80). With online delete there are
  two directories, and a rotation makes a new one and drops the oldest (R83, R84).
- Mapped, not opened by descriptor: the program file and the shared libraries.

The collector prints these by role and base name. Any other file is printed as
`other` with a number in place of its name, and directories only as `d1`, `d2`.

## 6. "The node reads nothing from disk" is a statement about the cache

`read_bytes` in `/proc/PID/io` counts only bytes fetched from the storage layer
(R86, R87); a read answered from the page cache adds to `rchar` and not to
`read_bytes` (R85). An earlier run of the `thread-io` tool on the same node
showed `read_bytes` 0 next to 281.9 MB of `rchar` in 15 minutes. Zero disk reads
does not mean the node does not read its files; it means every read was already
in memory. Whether that stays true is what this tool looks at:

- `store_cached`: share of the node store's pages in the cache (lowest sample).
  Below 90 % is WARN: part of the store would have to come from disk.
- `recent_evictions`: recently evicted pages in files the node holds. Any is WARN.
- `refault_rate`: `workingset_refault_file` per second over the window; 1 or
  more is WARN.
- `dirty_backlog`: the cgroup's dirty plus writeback pages against its `file`
  figure, worst sample; over 10 % is WARN.
- `reconcile`: section 3.
- `residency_read`, `cgroup_read`, `host_read`: UNKNOWN when a file could not be
  asked, a descriptor, mapping or directory could not be read, or a figure is
  missing. Any of them makes the verdict UNKNOWN.
- `fincore_crosscheck`: when fincore is installed, its page count for every file
  in the first and last sample must be within 8 pages or 1 % of cachestat's.
  When it is not installed this check is UNKNOWN and the verdict line names it
  (`unknown_parts=fincore_crosscheck`); the other grades still stand, because
  they do not use fincore.

The limits are reading aids chosen before the recorded run, after a two-sample
trial; they are not thresholds from the kernel or from Post Fiat.

## 7. What the sample run showed (one node, 15 minutes)

Details and arithmetic are in [`sample-run/REPORT.md`](sample-run/REPORT.md).

- The node's cgroup held 266 MiB of file cache (68,091 to 70,589 pages), 24.4 to
  25.0 % of the host's file cache.
- Debug log files held as many pages as 81 to 82 % of that figure: the current
  `debug.log` (78 to 81 MiB, fully cached) and five rotated logs (138 MiB, fully
  cached, not open in the node). The files the node holds open or mapped were
  41 to 43 % of the figure; with the rotated logs the listed files were 92.7 to
  93.0 %.
- The node store was 9 to 11 MiB and fully cached in all 16 samples; the SQLite
  files 4.8 MiB. No page was read back after eviction (`workingset_refault_file`
  did not move) and the cgroup's `pgscan` and `pgsteal` did not move.
- The 695 MiB program file had 10.3 MiB in memory and 175,361 shadow entries.
- Every minute's change in the cgroup's file cache equalled the change in the
  listed files, page for page; a constant 4,956 pages (19.4 MiB) were charged to
  the cgroup and not found in any listed file.
- Two events fell in the window: both WAL files were cut back to 1,582,080 bytes
  (their cached pages went with them), and a node store rotation removed the old
  archive directory from the cache within one minute.

## 8. Limits

- One node, one 15-minute window, one kernel (7.0). A sample is not atomic: the
  files are asked one after another (8 to 70 ms a sample in the sample run).
- cachestat needs Linux 6.5. On an older kernel every file gets an `x` line with
  `reason=nosys` and the run is UNKNOWN; the collector has no mincore fallback.
- The fincore comparison was exercised only with a stand-in program in the
  self-test; real fincore was not run (not installed on the host, and nothing was
  installed for this work).
- Files are found through the process's descriptors, its mappings and the
  directories of its open files, 200 files a directory at most. A mapped path
  that is not a regular file is counted as unreadable.
- Who is charged for a page is not visible per file; section 3 is the reason the
  check has slack and two bounds.
- Only the main process of the container is looked at.
