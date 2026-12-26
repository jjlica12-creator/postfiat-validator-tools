# Where the node's memory sits: smaps attribution

## Input

- `sample-run/snap1.txt` and `sample-run/snap2.txt`: two snapshots of one postfiatd 1.0.9 process, taken 946 seconds apart on 2026-12-26 with `host-snapshot.sh`. Each holds `/proc/PID/smaps` (read once), with `/proc/PID/status` and `/proc/PID/smaps_rollup` read just before and just after it, and the SHA-256 of the smaps text computed on the host.
- SHA-256 of the two files: `60c5b33445fc0bab144bc489f5e737e97042d184f0512fbddc2300eb13d2819e` and `ffb3c1f17ab74d2c0ee1648933e868a7876295ec217db29c92ddbfc5325353a7`. The hashes of the smaps text inside them are in the tables below.
- Node: a testnet validator in Docker on a host with 2 CPUs, 3.8 GB of memory and 8 GB of swap; process up 23 days.

## What the tool found

### Snapshot 1

- smaps: 6344 lines, 244 mappings, SHA-256 `a460d23cf3a553b4e79f627bf4b514d277bdcb2af816a12cb4dd6b0f4e66d777` (equal to the hash printed on the host)
- read 2026-12-26T19:26:54Z to 2026-12-26T19:26:54Z UTC, kernel 7.0.0-1018-aws, 2 CPUs, malloc settings in the process environment: 0

| class | mappings | Size kB | Rss kB | Swap kB | Rss+Swap kB | share % | Private_Dirty kB | AnonHugePages kB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| binary | 5 | 50984 | 10580 | 340 | 10920 | 0.2 | 380 | 0 |
| library | 25 | 5956 | 1544 | 20 | 1564 | 0.0 | 88 | 0 |
| file_shared | 3 | 1528 | 88 | 0 | 88 | 0.0 | 32 | 0 |
| file_bss | 4 | 456 | 204 | 212 | 416 | 0.0 | 200 | 0 |
| main_heap | 1 | 50668 | 2328 | 1560 | 3888 | 0.1 | 2316 | 0 |
| arena_heap | 71 | 4495420 | 1270284 | 2792636 | 4062920 | 89.1 | 1236724 | 0 |
| arena_heap_mixed | 2 | 100580 | 2868 | 2444 | 5312 | 0.1 | 2868 | 0 |
| arena_reserve | 54 | 192224 | 0 | 0 | 0 | 0.0 | 0 | 0 |
| thread_stack | 25 | 204800 | 336 | 32 | 368 | 0.0 | 336 | 0 |
| stack_guard | 25 | 100 | 0 | 0 | 0 | 0.0 | 0 | 0 |
| anon_named | 1 | 64 | 4 | 0 | 4 | 0.0 | 4 | 0 |
| anon_other | 23 | 487636 | 34740 | 438588 | 473328 | 10.4 | 34740 | 32768 |
| main_stack | 1 | 132 | 8 | 48 | 56 | 0.0 | 4 | 0 |
| kernel | 4 | 36 | 8 | 0 | 8 | 0.0 | 0 | 0 |
| all | 244 | 5590584 | 1322992 | 3235880 | 4558872 | 100.0 | 1277692 | 32768 |

Check against the kernel's own totals (read just before and just after smaps):

| figure | from smaps | before | after | result |
| --- | ---: | ---: | ---: | ---: |
| Rss: sum of mappings / smaps_rollup Rss | 1322992 | 1322992 | 1322992 | equal |
| Swap: sum of mappings / smaps_rollup Swap | 3235880 | 3235880 | 3235880 | equal |
| Pss: sum of mappings / smaps_rollup Pss | 1322658 | 1322658 | 1322658 | equal |
| Rss: sum of mappings / status VmRSS | 1322992 | 1322992 | 1322992 | equal |
| Swap: sum of mappings / status VmSwap | 3235880 | 3235880 | 3235880 | equal |
| Size without [vsyscall] / status VmSize | 5590580 | 5590580 | 5590580 | equal |

Arena heaps (64 MB windows): 73 found, 19 of them full, 2 sharing a mapping with other memory.

- writable part of all heaps: 4591904 kB of 4784128 kB reserved (96.0 %)
- in the 71 heaps with a mapping of their own: Rss 1270284 kB, Swap 2792636 kB, writable but neither resident nor swapped 432500 kB
- arena heap classes together: 4068232 kB resident or swapped, 89.2 % of the process
- glibc's default arena limit for 2 CPUs is 16, the main arena included, so these 73 heaps belong to between 1 and 15 arenas; at least one arena has 5 or more heaps. smaps does not show which heap belongs to which arena.
- thread stack mappings: 25; threads in status: 23 (the main thread uses `[stack]`; glibc keeps the stacks of finished threads for reuse)

### Snapshot 2

- smaps: 6344 lines, 244 mappings, SHA-256 `6d8bbf2d09533e04103dfb209a1c2716af7422697ff8463752424844351e909c` (equal to the hash printed on the host)
- read 2026-12-26T19:42:40Z to 2026-12-26T19:42:41Z UTC, kernel 7.0.0-1018-aws, 2 CPUs, malloc settings in the process environment: 0

| class | mappings | Size kB | Rss kB | Swap kB | Rss+Swap kB | share % | Private_Dirty kB | AnonHugePages kB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| binary | 5 | 50984 | 10580 | 340 | 10920 | 0.2 | 380 | 0 |
| library | 25 | 5956 | 1544 | 20 | 1564 | 0.0 | 88 | 0 |
| file_shared | 3 | 1528 | 88 | 0 | 88 | 0.0 | 40 | 0 |
| file_bss | 4 | 456 | 204 | 212 | 416 | 0.0 | 200 | 0 |
| main_heap | 1 | 50668 | 2332 | 1560 | 3892 | 0.1 | 2320 | 0 |
| arena_heap | 71 | 4496860 | 1272032 | 2792548 | 4064580 | 89.1 | 1238432 | 0 |
| arena_heap_mixed | 2 | 100580 | 2868 | 2444 | 5312 | 0.1 | 2868 | 0 |
| arena_reserve | 54 | 190784 | 0 | 0 | 0 | 0.0 | 0 | 0 |
| thread_stack | 25 | 204800 | 336 | 32 | 368 | 0.0 | 336 | 0 |
| stack_guard | 25 | 100 | 0 | 0 | 0 | 0.0 | 0 | 0 |
| anon_named | 1 | 64 | 4 | 0 | 4 | 0.0 | 4 | 0 |
| anon_other | 23 | 487636 | 34740 | 438588 | 473328 | 10.4 | 34740 | 32768 |
| main_stack | 1 | 132 | 8 | 48 | 56 | 0.0 | 4 | 0 |
| kernel | 4 | 36 | 8 | 0 | 8 | 0.0 | 0 | 0 |
| all | 244 | 5590584 | 1324744 | 3235792 | 4560536 | 100.0 | 1279412 | 32768 |

Check against the kernel's own totals (read just before and just after smaps):

| figure | from smaps | before | after | result |
| --- | ---: | ---: | ---: | ---: |
| Rss: sum of mappings / smaps_rollup Rss | 1324744 | 1324744 | 1324744 | equal |
| Swap: sum of mappings / smaps_rollup Swap | 3235792 | 3235792 | 3235792 | equal |
| Pss: sum of mappings / smaps_rollup Pss | 1324410 | 1324410 | 1324410 | equal |
| Rss: sum of mappings / status VmRSS | 1324744 | 1324744 | 1324744 | equal |
| Swap: sum of mappings / status VmSwap | 3235792 | 3235792 | 3235792 | equal |
| Size without [vsyscall] / status VmSize | 5590580 | 5590580 | 5590580 | equal |

Arena heaps (64 MB windows): 73 found, 19 of them full, 2 sharing a mapping with other memory.

- writable part of all heaps: 4593344 kB of 4784128 kB reserved (96.0 %)
- in the 71 heaps with a mapping of their own: Rss 1272032 kB, Swap 2792548 kB, writable but neither resident nor swapped 432280 kB
- arena heap classes together: 4069892 kB resident or swapped, 89.2 % of the process
- glibc's default arena limit for 2 CPUs is 16, the main arena included, so these 73 heaps belong to between 1 and 15 arenas; at least one arena has 5 or more heaps. smaps does not show which heap belongs to which arena.
- thread stack mappings: 25; threads in status: 23 (the main thread uses `[stack]`; glibc keeps the stacks of finished threads for reuse)

### Change from snapshot 1 to snapshot 2

- time between the two reads: 946 s

| class | mappings | Size kB | Rss kB | Swap kB | Rss+Swap kB |
| --- | ---: | ---: | ---: | ---: | ---: |
| binary | 0 | 0 | 0 | 0 | 0 |
| library | 0 | 0 | 0 | 0 | 0 |
| file_shared | 0 | 0 | 0 | 0 | 0 |
| file_bss | 0 | 0 | 0 | 0 | 0 |
| main_heap | 0 | 0 | +4 | 0 | +4 |
| arena_heap | 0 | +1440 | +1748 | -88 | +1660 |
| arena_heap_mixed | 0 | 0 | 0 | 0 | 0 |
| arena_reserve | 0 | -1440 | 0 | 0 | 0 |
| thread_stack | 0 | 0 | 0 | 0 | 0 |
| stack_guard | 0 | 0 | 0 | 0 | 0 |
| anon_named | 0 | 0 | 0 | 0 | 0 |
| anon_other | 0 | 0 | 0 | 0 | 0 |
| main_stack | 0 | 0 | 0 | 0 | 0 |
| kernel | 0 | 0 | 0 | 0 | 0 |
| all | 0 | 0 | +1752 | -88 | +1664 |

Arena heaps: 73 in both, 0 new, 0 gone.

- heaps whose Rss+Swap rose: 5 (together +1660 kB); fell: 0 (together 0 kB); unchanged: 68
- heaps whose writable part grew: 2 (together +1440 kB); shrank: 0 (together 0 kB)

Heaps with any change, largest Rss+Swap change first:

| heap base | in | writable kB | Rss kB | Swap kB | Rss+Swap kB |
| --- | ---: | ---: | ---: | ---: | ---: |
| `798688000000` | both | +676 | +672 | 0 | +672 |
| `798680000000` | both | 0 | +480 | 0 | +480 |
| `798698000000` | both | 0 | +256 | 0 | +256 |
| `798690000000` | both | +764 | +248 | 0 | +248 |
| `798874000000` | both | 0 | +4 | 0 | +4 |
| `7986c0000000` | both | 0 | +60 | -60 | 0 |
| `7986d8000000` | both | 0 | +4 | -4 | 0 |
| `7986e0000000` | both | 0 | +12 | -12 | 0 |
| `798700000000` | both | 0 | +4 | -4 | 0 |
| `798720000000` | both | 0 | +8 | -8 | 0 |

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

## Host commands and their output

Everything below ran over ssh as an administrator on the validator host. `VALIDATOR_HOST` stands
for the host; nothing else is changed in the commands. Claude Code ran them under the
operator's direction.

**Read-only attestation.** The commands read `/proc/PID/smaps` (once per snapshot),
`/proc/PID/smaps_rollup`, `/proc/PID/status`, `/proc/PID/maps` and `/proc/PID/environ` (only
to count variable names; no value is printed), and ran `docker inspect`, `uname`, `nproc`,
`getconf` and `date`. Inside the container one command ran before the task, to learn the C
library: `docker exec postfiatd sh -c 'ldd --version; cat /etc/os-release'`. No file was
written on the host or in the container, nothing was installed, restarted, stopped or
reconfigured, and no key, token or configuration file was read.

**Scoping, 19:24 UTC, before the task was accepted** (one ssh session): `uptime`, `nproc`,
`docker inspect -f '{{.State.Pid}}' postfiatd`, the `docker exec` above, `grep` for library
names in `/proc/PID/maps`, five lines of `/proc/PID/status`, `wc -l /proc/PID/maps`,
`head -25 /proc/PID/smaps_rollup`, and one `awk` count over `/proc/PID/maps`. It told me the
container has glibc 2.39 on Ubuntu 24.04, no other allocator library is mapped, and the map
has 244 lines.

**The two snapshots** (the script is `host-snapshot.sh` in this folder, sent over ssh so
that nothing is stored on the host):

```sh
ssh VALIDATOR_HOST 'bash -s' < host-snapshot.sh > sample-run/snap1.txt    # 19:26:54 UTC
ssh VALIDATOR_HOST 'bash -s' < host-snapshot.sh > sample-run/snap2.txt    # 19:42:40 UTC
```

Both ended with exit status 0 and nothing on standard error. The files are published as they
arrived. Everything each one holds in front of the smaps text:

`sample-run/snap1.txt`

```
#@ meta
utc_start 2026-12-26T19:26:54Z
kernel 7.0.0-1018-aws
cores 2
page_kb 4
malloc_env_vars 0
#@ status_before
Name:	postfiatd
VmPeak:	 5656116 kB
VmSize:	 5590580 kB
VmHWM:	 2591968 kB
VmRSS:	 1322992 kB
RssAnon:	 1311256 kB
RssFile:	   11736 kB
RssShmem:	       0 kB
VmData:	 5339752 kB
VmStk:	     132 kB
VmExe:	   30428 kB
VmLib:	    3716 kB
VmPTE:	    9508 kB
VmSwap:	 3235880 kB
Threads:	23
#@ rollup_before
63fec48e8000-7ffda8a5e000 ---p 00000000 00:00 0                          [rollup]
Rss:             1322992 kB
Pss:             1322658 kB
Pss_Dirty:       1277692 kB
Pss_Anon:        1311256 kB
Pss_File:          11402 kB
Pss_Shmem:             0 kB
Shared_Clean:        660 kB
Shared_Dirty:          0 kB
Private_Clean:     44640 kB
Private_Dirty:   1277692 kB
Referenced:      1269100 kB
Anonymous:       1311256 kB
KSM:                   0 kB
LazyFree:              0 kB
AnonHugePages:     32768 kB
ShmemPmdMapped:        0 kB
FilePmdMapped:         0 kB
Shared_Hugetlb:        0 kB
Private_Hugetlb:       0 kB
Swap:            3235880 kB
SwapPss:         3235880 kB
Locked:                0 kB
#@ rollup_after
63fec48e8000-7ffda8a5e000 ---p 00000000 00:00 0                          [rollup]
Rss:             1322992 kB
Pss:             1322658 kB
Pss_Dirty:       1277692 kB
Pss_Anon:        1311256 kB
Pss_File:          11402 kB
Pss_Shmem:             0 kB
Shared_Clean:        660 kB
Shared_Dirty:          0 kB
Private_Clean:     44640 kB
Private_Dirty:   1277692 kB
Referenced:      1269100 kB
Anonymous:       1311256 kB
KSM:                   0 kB
LazyFree:              0 kB
AnonHugePages:     32768 kB
ShmemPmdMapped:        0 kB
FilePmdMapped:         0 kB
Shared_Hugetlb:        0 kB
Private_Hugetlb:       0 kB
Swap:            3235880 kB
SwapPss:         3235880 kB
Locked:                0 kB
#@ status_after
Name:	postfiatd
VmPeak:	 5656116 kB
VmSize:	 5590580 kB
VmHWM:	 2591968 kB
VmRSS:	 1322992 kB
RssAnon:	 1311256 kB
RssFile:	   11736 kB
RssShmem:	       0 kB
VmData:	 5339752 kB
VmStk:	     132 kB
VmExe:	   30428 kB
VmLib:	    3716 kB
VmPTE:	    9508 kB
VmSwap:	 3235880 kB
Threads:	23
#@ smaps_sha256
a460d23cf3a553b4e79f627bf4b514d277bdcb2af816a12cb4dd6b0f4e66d777
#@ smaps_lines
6344
#@ utc_end
2026-12-26T19:26:54Z
```

`sample-run/snap2.txt`

```
#@ meta
utc_start 2026-12-26T19:42:40Z
kernel 7.0.0-1018-aws
cores 2
page_kb 4
malloc_env_vars 0
#@ status_before
Name:	postfiatd
VmPeak:	 5721652 kB
VmSize:	 5590580 kB
VmHWM:	 2591968 kB
VmRSS:	 1324744 kB
RssAnon:	 1313008 kB
RssFile:	   11736 kB
RssShmem:	       0 kB
VmData:	 5341192 kB
VmStk:	     132 kB
VmExe:	   30428 kB
VmLib:	    3716 kB
VmPTE:	    9512 kB
VmSwap:	 3235792 kB
Threads:	23
#@ rollup_before
63fec48e8000-7ffda8a5e000 ---p 00000000 00:00 0                          [rollup]
Rss:             1324744 kB
Pss:             1324410 kB
Pss_Dirty:       1279412 kB
Pss_Anon:        1313008 kB
Pss_File:          11402 kB
Pss_Shmem:             0 kB
Shared_Clean:        660 kB
Shared_Dirty:          0 kB
Private_Clean:     44672 kB
Private_Dirty:   1279412 kB
Referenced:      1271000 kB
Anonymous:       1313008 kB
KSM:                   0 kB
LazyFree:              0 kB
AnonHugePages:     32768 kB
ShmemPmdMapped:        0 kB
FilePmdMapped:         0 kB
Shared_Hugetlb:        0 kB
Private_Hugetlb:       0 kB
Swap:            3235792 kB
SwapPss:         3235792 kB
Locked:                0 kB
#@ rollup_after
63fec48e8000-7ffda8a5e000 ---p 00000000 00:00 0                          [rollup]
Rss:             1324744 kB
Pss:             1324410 kB
Pss_Dirty:       1279412 kB
Pss_Anon:        1313008 kB
Pss_File:          11402 kB
Pss_Shmem:             0 kB
Shared_Clean:        660 kB
Shared_Dirty:          0 kB
Private_Clean:     44672 kB
Private_Dirty:   1279412 kB
Referenced:      1271000 kB
Anonymous:       1313008 kB
KSM:                   0 kB
LazyFree:              0 kB
AnonHugePages:     32768 kB
ShmemPmdMapped:        0 kB
FilePmdMapped:         0 kB
Shared_Hugetlb:        0 kB
Private_Hugetlb:       0 kB
Swap:            3235792 kB
SwapPss:         3235792 kB
Locked:                0 kB
#@ status_after
Name:	postfiatd
VmPeak:	 5721652 kB
VmSize:	 5590580 kB
VmHWM:	 2591968 kB
VmRSS:	 1324744 kB
RssAnon:	 1313008 kB
RssFile:	   11736 kB
RssShmem:	       0 kB
VmData:	 5341192 kB
VmStk:	     132 kB
VmExe:	   30428 kB
VmLib:	    3716 kB
VmPTE:	    9512 kB
VmSwap:	 3235792 kB
Threads:	23
#@ smaps_sha256
6d8bbf2d09533e04103dfb209a1c2716af7422697ff8463752424844351e909c
#@ smaps_lines
6344
#@ utc_end
2026-12-26T19:42:41Z
```

**Search of the node's source** for allocator tuning (on the workstation, in a copy of the
v1.0.9 source tree fetched from GitHub and deleted afterwards):

```sh
grep -rn -E 'malloc_trim|mallopt|M_ARENA_MAX|MALLOC_ARENA|M_TRIM_THRESHOLD|M_MMAP_THRESHOLD' . \
    --include='*.cpp' --include='*.h' --include='*.hpp' --include='*.ipp' --include='*.c' \
    --include='*.cmake' --include='CMakeLists.txt' --include='Dockerfile' --include='*.sh' \
    --include='*.py' --include='*.cfg'
```

It printed nothing.

**Validator health** (`postfiat-health-report`, read-only) at 19:23 UTC, before the first
snapshot: OVERALL PASS, 17 pass, 0 warn, 0 fail; state proposing, 21 peers, validated ledger
2 s old. The run after the second snapshot is in the checks section.

## Checks

**Self-test** (`python3 selftest.py`): two hand-made snapshots, 71 and 69 mappings, the
expected class of every mapping typed by hand, totals summed in the test from that table and
several also written out as plain numbers. Final result:

```
280 checks, 0 failed
```

How it got there, in order. First run: 214 checks, 11 failed. All 11 were my own typed
expectations (two totals I had added up wrongly, six figures that follow from them, two
percentages, one line number); the tool's output was right each time and the tool was not
changed. After the first mutation run I added 28 mappings and 62 checks; that run had one
failure, again my expectation (the last line of the report). The two mappings and four checks
added after the second mutation run passed at once.

**Mutation run** (`python3 mutants.py`): copies of the tool with one small change each; the
self-test must fail on every copy. Final result:

```
159 mutants, 159 caught, 0 survived, 0 not applied
```

First run: 158 mutants, 131 caught, 27 survived. The survivors were real gaps in the
fixture (for example: a heap directly behind a full heap, a heap whose two mappings start
below its base, a mapping behind a heap's small reserve that must not count as a thread
stack, a hole between a guard and the mapping behind it, a program name that only starts
like the node's). Second run, after extending the fixture: 160 mutants, 155 caught, 5
survived. Third run: all caught. Three conditions in the tool turned out to be unable to
change any result and were removed instead of tested (two in the walk back from a heap's
reserve, one in the full-heap rule); their mutants left the list, which is why the count
moved from 158 to 160 to 159.

**Source references** (`sh check-refs.sh`): every reference of NOTE.md against the tagged
sources, with the SHA-256 of each fetched file:

```
81b608d7eff41299a50f0b6e265d2bd6860f95f324fde89826ea2841062cf1bb  glibc malloc/arena.c
5c2e41a83c1c4d1ddaaad761088b93469110a79067ba6485eb594a0423048663  glibc malloc/malloc.c
558ed8a632e4dd04497017674a3207473b551e3933077a70c4afd999380498cf  glibc nptl/allocatestack.c
c096ca45f90376987b2a2c7bd25dad4ebaf17ac0ce37e1af2c6d139bd11981bf  linux Documentation/filesystems/proc.rst
dac28bb4d5980820d03d1937d0980d322e1fa686378c64a4b326f668d6fd397b  postfiatd Dockerfile
2d467679b38c3dc21b4de6ee16fe17b20feb16dfaa3fa0b5ed0b46a3b1376c93  postfiatd cmake/RippledInterface.cmake
3b5ed94a589d078eb2a6bae30f0f0b3213159d6f18b7d20d1ee7b5cf0fda1076  postfiatd cmake/RippledSettings.cmake
3f206ee09efe05dc15a82478e24c334d506b744a5a0675e637947acdcda790a7  postfiatd conanfile.py
92c05f5d2fb392396032036f590fb71349561fbe0695b57e4cfeabbe3c471343  postfiatd include/xrpl/basics/SlabAllocator.h
4329cbc338ade31f31a00942e336d9674f46e2b0364cd72a7e2bc04182f6f7d2  postfiatd src/xrpld/shamap/SHAMapItem.h
51 references checked, 0 problems
```

All rows were right on the first run. Each line number was printed with `grep -n` or `sed -n`
from the tagged file before it was written down.

**Second count with awk** (`awk -f second-opinion.awk`): the class totals of both snapshots
from a separate POSIX awk program. Columns: snapshot, class, mappings, Size, Rss, Pss,
Private_Dirty, Swap, AnonHugePages, Rss+Swap (kB).

```
1,binary,5,50984,10580,10580,380,340,0,10920
1,library,25,5956,1544,1218,88,20,0,1564
1,file_shared,3,1528,88,88,32,0,0,88
1,file_other,0,0,0,0,0,0,0,0
1,file_bss,4,456,204,204,200,212,0,416
1,main_heap,1,50668,2328,2328,2316,1560,0,3888
1,arena_heap,71,4495420,1270284,1270284,1236724,2792636,0,4062920
1,arena_heap_mixed,2,100580,2868,2868,2868,2444,0,5312
1,arena_reserve,54,192224,0,0,0,0,0,0
1,thread_stack,25,204800,336,336,336,32,0,368
1,stack_guard,25,100,0,0,0,0,0,0
1,anon_named,1,64,4,4,4,0,0,4
1,anon_other,23,487636,34740,34740,34740,438588,32768,473328
1,anon_noaccess,0,0,0,0,0,0,0,0
1,main_stack,1,132,8,8,4,48,0,56
1,kernel,4,36,8,0,0,0,0,8
2,binary,5,50984,10580,10580,380,340,0,10920
2,library,25,5956,1544,1218,88,20,0,1564
2,file_shared,3,1528,88,88,40,0,0,88
2,file_other,0,0,0,0,0,0,0,0
2,file_bss,4,456,204,204,200,212,0,416
2,main_heap,1,50668,2332,2332,2320,1560,0,3892
2,arena_heap,71,4496860,1272032,1272032,1238432,2792548,0,4064580
2,arena_heap_mixed,2,100580,2868,2868,2868,2444,0,5312
2,arena_reserve,54,190784,0,0,0,0,0,0
2,thread_stack,25,204800,336,336,336,32,0,368
2,stack_guard,25,100,0,0,0,0,0,0
2,anon_named,1,64,4,4,4,0,0,4
2,anon_other,23,487636,34740,34740,34740,438588,32768,473328
2,anon_noaccess,0,0,0,0,0,0,0,0
2,main_stack,1,132,8,8,4,48,0,56
2,kernel,4,36,8,0,0,0,0,8
```

These 32 rows are byte for byte the rows of `classes.csv` (`reproduce.sh` compares them, and
does the same on the three fixture files). They agreed on the first comparison. The awk
program follows the same written rules as the tool, so it is a second implementation and a
second sum, not a second opinion on the rules themselves.

**Validator health after the second snapshot** (`postfiat-health-report`, read-only; the
validator key and a loopback address are replaced in this copy):

```
postfiat-health-report  2026-12-26 19:50:06 UTC
[PASS] container                  status=running
[PASS] restart policy             unless-stopped
[PASS] restarts                   up 553.6 h since 2026-12-03 18:14 UTC, docker restarts=0
[PASS] version                    1.0.9 (newest seen in last scoring round: 1.0.9)
[PASS] server state               proposing for 553.6 h
[PASS] validator key              (key removed) (matches expected)
[PASS] peers                      21
[PASS] ledger freshness           validated ledger 9249325 age 1 s
[PASS] amendment blocked          False
[PASS] consensus                  last close: 24 proposers (quorum 17), converged in 2.001 s
[PASS] load factor                1
[PASS] validator list (UNL file)  status=active, expires in 495 days
[PASS] Dynamic UNL                on current UNL (25 seats)
[PASS] agreement                  last full day 100.000%, 30-day mean 99.893% over 30 days
[PASS] recent errors (1 h)        FTL=0, ERR=0 (+0 peer-connection, +0 missing-node), WRN=0
[PASS] admin ports                only 2559 public; admin ports on loopback
[PASS] disk                       73% free (60 GB)
OVERALL: PASS  (17 pass, 0 warn, 0 fail)
```
