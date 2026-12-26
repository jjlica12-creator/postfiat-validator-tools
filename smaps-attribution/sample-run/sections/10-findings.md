## Findings

Written by hand from the tables above and from `heaps.csv`. One testnet validator, postfiatd
1.0.9 in Docker (Ubuntu 24.04, glibc 2.39), 2 CPUs, 3.8 GB of memory, 8 GB of swap, process
up 23 days. Snapshot 1 at 19:26:54 UTC and snapshot 2 at 19:42:40 UTC on 2026-12-26.

**Where the memory sits (snapshot 1)**

- The process holds 4,558,872 kB: 1,322,992 kB in memory and 3,235,880 kB in swap (71.0 %).
- **Arena heaps hold 89.2 % of it**: 4,068,232 kB in 73 heaps of glibc's allocator
  (4,062,920 kB in 71 heaps with a mapping of their own, 5,312 kB in two mappings that a heap
  shares with other memory).
- **Nine large blocks hold another 10.3 %**: 471,040 kB in nine anonymous mappings flagged
  `hg`, of 46 MB (four), 60 MB (three), 56 MB (one) and 40 MB (one). These are the slab sizes
  of the node's own item allocator (NOTE.md, "Large blocks"), and every one is completely
  resident or swapped. The other 14 mappings of the class `anon_other` hold 2,288 kB.
- **Everything else is 0.4 %** (17,312 kB): the program file 10,920 kB, the main heap
  3,888 kB, libraries 1,564 kB, 25 thread stacks 368 kB together, SQLite's mapped files 88 kB.
- 19 of the 73 heaps are full (one 64 MB writable mapping, no reserve left). 61 heaps have
  a writable part of 60,000 kB or more, 12 have less (48,020 to 58,952 kB). In total
  4,591,904 kB of the 4,784,128 kB reserved for heaps is writable (96.0 %).
- In the 71 heaps with a mapping of their own, 432,500 kB of the 4,495,420 kB writable
  (9.6 %) is neither in memory nor in swap: never touched, or given back by a trim.
- 56 of the 73 heaps are more than half in swap; 9 have nothing in swap. The kernel has moved
  2,795,080 kB of heap memory to swap and it stayed there, which fits memory the node is not
  reading.
- The process environment has no malloc settings, so the default limit of 16 arenas applies
  (15 besides the main one). 73 heaps in at most 15 arenas means at least one arena has five
  or more heaps. **How many arenas there are cannot be read from smaps**, so this report
  gives the heap count and these bounds instead of an arena count.
- 25 thread stack mappings for 23 threads (22 besides the main thread): three stacks are
  kept from finished threads. All are 8,192 kB and flagged `nh`.

**What changed in 946 seconds**

- The process grew by 1,664 kB (memory +1,752 kB, swap -88 kB).
- **All of it is in arena heaps**: +1,660 kB there, +4 kB in the main heap, 0 in every other
  class. The nine large blocks did not change by a single page.
- No mapping was added or removed (244 in both) and no heap was added: 73 in both.
- Four heaps took 1,656 kB of the growth (+672, +480, +256, +248 kB). They are the four
  heaps at the lowest addresses and all four have nothing in swap. Two of them grew their
  writable part (+676 and +764 kB, taken from their reserve); the other two touched pages
  inside ranges that were already writable.
- Five other heaps had 88 kB read back from swap (60, 4, 12, 4 and 8 kB) with no change in
  what they hold.

**How far this goes**

- 1,664 kB in 946 s would be 151,976 kB a day if it held. The host's sysstat history gave
  159,955 kB a day for Dec 18 to Dec 25 (`counts-growth/` in this repository). Two snapshots
  16 minutes apart do not establish a rate, and the agreement may be chance. What the pair
  does show is where the memory went in those 16 minutes.
- Together with `counts-growth/` (no counted object class explains the growth) this narrows
  the search: the growth is in glibc arena heaps, not in the item slabs, the main heap, the
  SQLite files, the stacks or the binary.
- Not established here: whether the heaps hold blocks that are still in use (a leak in the
  wider sense) or freed space that glibc cannot return (fragmentation), and which code asks
  for the memory. smaps cannot answer either.
- The classes are shapes (NOTE.md, "How the tool decides"). The totals do not depend on
  them: both snapshots sum exactly to `smaps_rollup`, `VmRSS`, `VmSwap` and `VmSize` read
  before and after.

**For the operator of this node:** nothing to change today. Swap is holding the cold heaps
(5.0 GB of 8 GB swap was free earlier the same day), the validator was proposing with a PASS
health report before and after the snapshots, and no restart or setting was touched.
