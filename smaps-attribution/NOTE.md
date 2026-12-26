# Reading /proc/PID/smaps for a postfiatd node

A note for validator operators. It explains what the kernel's per-mapping memory file says
about a postfiatd process, how the C library's memory allocator shows up in it, and what you
can and cannot conclude. It was written for postfiatd 1.0.9 from the published Docker build
(Ubuntu 24.04, glibc 2.39) on Linux 7.0.

References look like `arena.c 30`: file name and line. Every one is a row of `refs.tsv`
(source, path, line, text on that line) and `check-refs.sh` checks them against the tagged
sources: glibc 2.39, Linux v7.0, postfiatd v1.0.9. The glibc references are to the upstream
2.39 tag. Ubuntu's package (2.39-0ubuntu8.9 in the container I looked at) carries patches on
top that I did not compare.

## Why look at smaps

`get_counts` counts the node's own objects and `server_info` knows nothing about memory.
When a node's memory keeps growing and those do not explain it (see `counts-growth/` in this
repository), the next question is where in the process the memory sits. The kernel answers
that per mapping in `/proc/PID/smaps`.

Reading it is read-only, needs root (or the process's own user), and for this node takes well
under a second: 244 mappings, about 6,300 lines.

## The files

- `/proc/PID/smaps`: one block per mapping (a contiguous range of the process's addresses
  with one set of permissions). The first line is the same as in `/proc/PID/maps`: address
  range, permissions, offset, device, inode and, for some mappings, a name.
- `/proc/PID/smaps_rollup`: the same fields summed over all mappings (`proc.rst 152`). It
  can be derived from smaps (`proc.rst 629`), which makes it a check on any tool that sums
  smaps itself.
- `/proc/PID/status`: `VmRSS` and `VmSwap` are the process totals (`proc.rst 258`,
  `proc.rst 268`).

The three are separate reads, so on a busy process they can differ by a few pages.
`host-snapshot.sh` reads status and the rollup before and after smaps, and the tool says
whether its own sums lie inside the two reads.

## The fields that matter

| Field | Meaning | Use |
| --- | --- | --- |
| `Size` | Length of the address range. | Address space, not memory. A 64 MB range can hold 4 kB of memory. |
| `Rss` | The part that is in RAM now (`proc.rst 484`). | Memory in use. |
| `Pss` | Rss with shared pages divided among the processes sharing them (`proc.rst 488`). | Same as Rss for a container with one process, apart from shared libraries. |
| `Private_Dirty` | Pages only this process has, changed since they were mapped. | For anonymous memory nearly equal to Rss. |
| `Swap` | The part that was written out to swap (`proc.rst 540`). | Still belongs to the process; it comes back when touched. |
| `AnonHugePages` | The part backed by 2 MB pages (`proc.rst 531`). | Explains Rss that moves in 2 MB steps. |
| `VmFlags` | Kernel flags of the mapping, for example `hg` and `nh` for huge pages advised or refused (`proc.rst 582`, `proc.rst 583`). | Tells kinds of mapping apart. |

**Rss + Swap** is what the process holds. On a host with swap, Rss alone goes down when the
kernel swaps pages out, although the process has not given anything back. This note and the
tool use Rss + Swap as "the footprint".

## What the mappings are

Named by the kernel: `[heap]` is the program's original heap and `[stack]` the main thread's
stack (`proc.rst 425`, `proc.rst 426`); `[anon:NAME]` is anonymous memory that the program
gave a name (`proc.rst 429`). A path is a file: the program itself, a shared library, or a
file the node mapped (its SQLite databases map small `-shm` files).

Everything without a name is anonymous memory, and this is where a node's memory is. glibc
creates it in four ways.

**1. The main arena, `[heap]`.** The first allocator pool grows the classic heap with `brk`
(`malloc.c 2709`). In the node I looked at it was 50 MB of address space and under 4 MB of
memory: almost nothing.

**2. Arena heaps.** A process with several threads gets more pools ("arenas"), so that
threads do not wait for each other. An arena other than the main one takes its memory in
"heaps" of a fixed maximum size: `HEAP_MAX_SIZE` is twice `DEFAULT_MMAP_THRESHOLD_MAX`
(`arena.c 30`), which is 32 MB on a 64-bit system (`malloc.c 957`), so 64 MB. A heap looks
like this in smaps:

- glibc reserves address space with no access (`PROT_NONE`), twice the size it needs, and
  cuts it down so that the heap starts on a 64 MB boundary (`arena.c 414`). It needs the
  boundary because it finds the heap of any pointer by rounding the pointer down
  (`arena.c 147`).
- It makes the first part readable and writable (`arena.c 441`), and more as the heap grows
  (`arena.c 490`).

So a heap is an anonymous `rw-p` mapping that starts on a 64 MB boundary, followed by an
anonymous `---p` mapping that runs to the next boundary. The `rw-p` part is what the heap
has ever needed, the `---p` part is only reserved. A heap that is completely used is one
64 MB `rw-p` mapping.

When a heap is full the arena gets another (`malloc.c 2617` tries to grow, `malloc.c 2623`
makes a new heap, `malloc.c 2627` links it to the old one). Each heap records its arena and
the heap before it (`arena.c 68`, `arena.c 69`). **This link is inside the process's memory.
smaps does not show which heap belongs to which arena, so the number of arenas cannot be
read from smaps**, only the number of heaps.

**3. Large blocks.** A request at or above the mmap threshold gets a mapping of its own
(`malloc.c 2564`). The threshold starts at 128 kB (`malloc.c 946`) and glibc raises it as
the program frees large blocks, up to the 32 MB above. These are anonymous `rw-p` mappings
of any size that do not fit the heap pattern. Anything else in the process that calls `mmap`
itself looks the same.

postfiatd has one known user of such blocks. The items of its ledger trees (`SHAMapItem`)
come from its own slab allocator, which takes memory in slabs of 60, 46, 60, 56, 40, 46 and
60 MB for seven item sizes (`SHAMapItem.h 118` to `SHAMapItem.h 125`). Each slab is one
aligned allocation (`SlabAllocator.h 243`), far above the mmap threshold, and the node asks
the kernel for huge pages on it (`SlabAllocator.h 256`), which sets the `hg` flag. So an
anonymous mapping of exactly 40, 46, 56 or 60 MB with `hg` in its `VmFlags` is very likely
an item slab. The tool does not have a class for them; they are in `anon_other`.

**4. Thread stacks.** glibc maps each thread's stack with no access first (`allocatestack.c 366`)
and then opens everything but the guard (`allocatestack.c 170`). In smaps that is a small
`---p` mapping (the guard, one page by default) directly followed by an `rw-p` mapping
(8 MB by default). Stacks of finished threads are kept for reuse (`allocatestack.c 74`), so
there can be more stack mappings than threads.

## How many arenas

glibc starts with one arena, the main one (`arena.c 97`). When a thread needs an arena and
none is free, a new one is made as long as the count is below the limit (`arena.c 853`);
otherwise the thread shares an existing one (`arena.c 862`). The limit is eight per CPU on a
64-bit system (`malloc.c 1921`, `arena.c 837`) unless `arena_max` is set (`arena.c 831`),
which the environment variable `MALLOC_ARENA_MAX` or the tunable `glibc.malloc.arena_max`
does. The count that is compared includes the main arena. On a 2-CPU host that is at most 16
arenas, so at most 15 arenas made of 64 MB heaps.

**The limit is on arenas, not on heaps.** One arena can have any number of heaps. A process
with 73 heaps and at most 15 such arenas has at least one arena with five or more heaps.

## When memory goes back to the system

- A heap's top is cut back only when the free space at the very top of the arena reaches the
  trim threshold (`arena.c 587`; 128 kB by default, `malloc.c 904`, and set to twice the mmap
  threshold whenever glibc raises that one, `malloc.c 3384`), checked when memory is freed
  (`malloc.c 4795`). The pages are released with `MADV_DONTNEED` and the mapping stays
  writable (`arena.c 525`). That is why a heap's `rw-p` part can be larger than its
  Rss + Swap.
- A whole heap is unmapped only when it is the arena's top heap and completely free
  (`arena.c 567`).
- Free space below a block that is still in use stays with the process. glibc can reuse it
  for later requests of that arena, but it does not return it.

So one long-lived block near the top of a heap keeps everything below it. Whether a growing
arena is a leak (blocks never freed) or fragmentation (freed space that cannot be returned or
reused) **cannot be told from smaps**. Both look the same from outside.

## What postfiatd 1.0.9 does about its allocator

- The published image is built on Ubuntu 24.04 (`Dockerfile 17`) with the default options
  (`Dockerfile 61`), and the jemalloc option is off by default (`conanfile.py 47`,
  `RippledSettings.cmake 88`); it is described as a profiling option and only links jemalloc
  when it is set (`RippledInterface.cmake 39`). The node therefore uses glibc's allocator.
  The live map agrees: `libc.so.6` is mapped and no other allocator library is.
- A search of the v1.0.9 source for `malloc_trim`, `mallopt`, `M_ARENA_MAX`, `MALLOC_ARENA`,
  `M_TRIM_THRESHOLD` and `M_MMAP_THRESHOLD` finds nothing (command in the sample report), so
  the node does not tune or trim the allocator itself.
- `host-snapshot.sh` counts the `MALLOC_*`, `GLIBC_TUNABLES` and `LD_PRELOAD` variables in
  the process's environment without printing them. The node I looked at had none.

## How the tool decides

`smapsattr.py` puts every mapping in exactly one class. The rules, in the order they apply:

| Class | Rule |
| --- | --- |
| `arena_reserve` | Anonymous `---p`, shorter than 64 MB, ends on a 64 MB boundary, and the anonymous `rw-p` mappings directly in front of it reach back, without a hole, to the boundary 64 MB below (the heap's base) or past it. |
| `arena_heap` | The `rw-p` mappings between that base and the reserve. Also: an anonymous `rw-p` mapping of exactly 64 MB that starts on a boundary (a full heap). |
| `arena_heap_mixed` | The `rw-p` mapping in front of a reserve when it starts below the heap's base: the kernel merged the heap with other anonymous memory next to it, and smaps gives one Rss for both. |
| `main_heap`, `main_stack` | `[heap]`, `[stack]`. |
| `anon_named` | `[anon:...]`. |
| `kernel` | Other names in brackets (`[vdso]`, `[vvar]`, `[vsyscall]`). |
| `file_shared` | Any shared mapping (permission ends in `s`). |
| `binary` | A private file mapping whose file name is the program's (`--binary`, default `postfiatd`). |
| `library` | A private file mapping whose name ends in `.so` or `.so.N`. |
| `file_other` | Any other private file mapping. |
| `thread_stack`, `stack_guard` | Anonymous `rw-p` directly behind an anonymous `---p` mapping of at most 64 kB (`--guard-max-kb`) that is not a heap's reserve; that `---p` mapping is the guard. |
| `file_bss` | Anonymous `rw-p` directly behind a private file mapping (a program's or library's zero-initialised data). |
| `anon_noaccess` | Any other anonymous `---p`. |
| `anon_other` | Any other anonymous mapping. Large blocks and everything the rules above do not recognise. |

These are shapes, not proof. What the rules cannot see:

- A 64 MB anonymous mapping on a boundary is taken as a heap even if something else made it.
- A full heap that the kernel merged with its neighbours on both sides has no mark left and
  counts as `anon_other`.
- Memory in `arena_heap_mixed` is partly not heap memory. The heaps file gives the length
  that lies below the base.
- A stack whose guard was removed or enlarged past 64 kB counts as `anon_other`.

The class totals are exact whatever the classes are called: every mapping is in one class, and
the tool checks its sums against `smaps_rollup` and `status`.

## What an operator can and cannot conclude

Can:

- Which kind of memory the footprint is in, and so where not to look. If arena heaps hold
  nearly everything, the binary, libraries, stacks, SQLite's mapped files and the main heap
  are not the problem.
- Whether growth between two snapshots is new address space (new heaps, larger `rw-p`
  parts) or pages touched inside ranges that were already writable.
- Which heaps changed. Heaps are listed by address and each has its own row.
- How much of the process is in swap, per class and per heap.
- Whether the arena limit is the default.

Cannot:

- Which code allocated the memory. smaps knows mappings, not callers.
- Leak or fragmentation (see above).
- How many arenas there are, or how full a heap is inside. A heap's Rss counts pages that
  were touched, including pages whose blocks have since been freed.
- A daily rate from two snapshots minutes apart. They show what moved in those minutes, and
  part of a node's memory is working memory that rises and falls with its caches (see
  `counts-growth/`). Compare snapshots hours or days apart before reading a rate from them.

Setting `MALLOC_ARENA_MAX` is the change most often suggested for glibc processes with many
arena heaps. Whether it helps this node is not known from this note: it needs a restart to
apply and a test on a node that is not validating. The limit is on arenas and the growth
seen here is in heaps, so fewer arenas would not by itself stop heaps from being added.

## Cost and safety of taking a snapshot

- Reading smaps makes the kernel walk the process's page tables while holding the process's
  memory-map lock for reading. The node keeps running; a thread that wants to change the map
  at that moment (map or unmap memory) may have to wait for the read. For this node the whole
  snapshot script, which reads smaps once, started and ended within one second. Do not read it
  in a tight loop.
- `host-snapshot.sh` writes nothing on the host. It prints to standard output, and what it
  prints holds no keys or addresses of other machines: file paths inside the container,
  process-local memory addresses, kernel version and CPU count.
- Nothing here restarts, reconfigures or installs anything.
