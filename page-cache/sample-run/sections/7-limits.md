## 7. Unknown parts, limits and deviations

- **UNKNOWN because of missing tooling:** `fincore_crosscheck`. fincore is not installed on the host and was not
  installed, so its count could not be set beside cachestat's. The verdict line names it
  (`unknown_parts=fincore_crosscheck`). Everything else in this report comes from cachestat, memory.stat and meminfo
  and does not depend on fincore. In the self-test the comparison is exercised with a stand-in program, not real fincore.
- **Method differs from the request's wording:** the request spoke of mincore/fincore; the collector uses the
  `cachestat` system call (already in the host's kernel), which needs no mapping and also gives dirty, writeback and
  evicted counts. NOTE.md section 1 describes both.
- **Reconciliation is a fit with slack, not an identity:** which cgroup a page is charged to is not visible per file
  (NOTE.md section 3). The 4,956 pages charged to the cgroup and not found in a listed file were not identified.
- A sample is not atomic: files are asked one after another (each sample took 8 to 70 ms from its first line to its last).
- One node, one 15-minute window. The limits of the checks are reading aids set before the recorded run, after trial
  samples on the same host; they are not kernel or Post Fiat thresholds.
- Not in this report: file content (none was read), paths, IP addresses, keys. Directories appear as d1 to d7, files
  of unknown kind as o1 to o3. Inode numbers, sizes and base names of known kinds of file are shown.
