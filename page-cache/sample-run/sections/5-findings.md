## 5. Findings

Sizes are pages of 4,096 bytes; MiB = pages x 4096 / 1048576.

1. **The cgroup's file cache was 68,091 to 70,589 pages (266.0 to 275.7 MiB), 24.38 to 25.04 % of the host's file cache.**
   First sample 68091 pages, last 68180, highest 70589 (sample 14).
2. **Debug log files held as many pages as 81.18 % of that figure at the first sample and 82.19 % at the last.** The current
   `debug.log`: 20075 to 20830 pages (78.4 to 81.4 MiB), fully cached. Five rotated logs, not open in the node: 35204 pages (137.5 MiB),
   fully cached and unchanged in all 16 samples. Which cgroup the rotated logs' pages are charged to is not visible
   per file; the fit in finding 6 (92.7 % with them, 41 % without) is the evidence that most are charged to the node's.
3. **The node store was fully cached in every sample** (`store_cached` 100.00): 2823 pages (11.0 MiB) at the first sample,
   2230 (8.7 MiB) at the last. SQLite databases, WAL and shm files: 1228 pages (4.8 MiB) at the first sample;
   `transaction.db` 68.58 % cached and `wallet.db` 0 % (9 shadow entries), both unchanged over the window.
4. **Nothing was read back after eviction and nothing was reclaimed.** `workingset_refault_file` 1031195 at both ends,
   `pgscan` and `pgsteal` unchanged, no recently evicted page in any file the node holds.
5. **The program file is mostly not in memory.** 2,630 of 177,991 pages cached (1.48 %), 175,361 shadow entries, unchanged.
   Asked through the container's overlay path the kernel reports 0 pages (`overlay-check.txt`; NOTE.md section 2).
6. **The per-file sums fit the cgroup figure the same way in every sample.** `listed` was 92.72 to 92.98 % of the cgroup's
   file cache and `held` 41.01 to 43.10 %. The difference cgroup minus listed was 4956 pages in the first sample and between 4956 and
   4956 over all 16 (19.4 MiB). In all 15 intervals the change of `listed` equals the change of the cgroup figure.
   What the 4956 pages are was not identified (candidates: files of another process in the same cgroup, deleted files,
   files outside the listed directories); not measured.
7. **Two events fell in the window.** Between samples 14 and 15 both WAL files went from 1,005 and 988 cached pages to
   387 each (file size 1,582,080 bytes) and the cgroup's file cache fell by 1,114 pages. Between samples 15 and 16 a
   node store rotation happened: the archive directory (2,093 + 124 pages) left the listing, the writable store went
   from 1,319 + 40 to 2,100 + 125 pages, a new store directory appeared with 3 + 2 pages, and the cgroup's file cache
   fell by 1,295 pages. Dirty pages were highest in sample 16 (488 pages, 0.72 % of the cgroup's `file`).
8. **Quiet minutes add 135 to 243 pages (0.5 to 0.9 MiB).** Intervals 1 to 13; 4 or 5 files move in each: `debug.log`,
   the two WAL files and the writable store's `nudb.dat` and `nudb.key`.

Reading for an operator: on this node the file cache around the validator is mostly log text (the current log and
rotated logs the node no longer has open); the files the node reads back (node store, SQLite) are a few MiB and the
node store was entirely in memory, with no sign of cache pressure in these 15 minutes. That is one window on one node; it says nothing about a host under memory pressure.
