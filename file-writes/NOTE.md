# Which files postfiatd writes, and how much of that shows as file growth: operator note

For postfiatd 1.0.9 on Linux. Every `file:line` below is a row of `refs.tsv`
and is checked by `check-refs.sh` against the tagged source (postfiatd v1.0.9,
Linux v7.0, NuDB 2.0.9, SQLite 3.49.1). The kernel, NuDB and SQLite tags are
the upstream ones; a distribution kernel or a packaged library can differ.
postfiatd takes `nudb/2.0.9` and `sqlite3/3.49.1` from its package manager
(`conanfile.py:29`, `:111`); I did not compare those packages with the tags.

The question behind it: `/proc/PID/io` says how much a node writes, and the
per-thread files say which thread (see `../thread-io`), but neither says which
file. This note says what can be learned about that from outside the process,
without tracing, and where that stops.

## 1. What the three sources tell you

| Source | Gives | Does not give |
| --- | --- | --- |
| `/proc/PID/fd/N` (a link) | which file, socket or pipe descriptor N is | anything about activity |
| `/proc/PID/fdinfo/N` | `pos`, the descriptor's current offset, and `flags`, the octal open flags (`Documentation/filesystems/proc.rst:2006`, `:2010`, `:2011`; printed by `fs/proc/fd.c:57`) | bytes written; an offset is not a counter |
| `stat` through the link | size in bytes and allocated 512-byte blocks (`include/uapi/linux/stat.h:131`), device and inode | writes that do not change the size |
| `/proc/PID/io` | `wchar`: bytes passed to write calls, sockets and pipes included (`proc.rst:1830`, `:1831`); `write_bytes`: bytes of file pages made dirty (`proc.rst:1865`, `:1866`) | which file |

Three facts decide how far these go.

- **A position moves only with plain `write()`.** `write()` works on the
  descriptor's own offset and stores it back (`fs/read_write.c:729`, `:740`,
  `:742`); `pwrite()` is handed an offset and stores nothing
  (`fs/read_write.c:784`, `:795`). A file written only with `pwrite()` shows
  `pos: 0` for ever.
- **With the append flag the kernel ignores the offset and writes at the end**
  (`O_APPEND` is octal 2000, `include/uapi/asm-generic/fcntl.h:35`; the write
  path sets the position to the file size, `fs/read_write.c:1749`, `:1750`).
  So an append-mode file written with `pwrite()` grows at its end while its
  `pos` stays 0. For an append-mode file written with `write()`, `pos` equals
  the size after each write, and the change in `pos` is exactly the bytes this
  descriptor wrote.
- **`write_bytes` counts whole pages when they become dirty**
  (`mm/page-writeback.c:2637`), not bytes handed to `write()`. A 100-byte
  append to a page that is already dirty adds nothing; a 100-byte change to a
  clean page adds a whole page (4096 bytes on x86-64 and arm64 with 4 KiB
  pages). Rewriting a page in place adds to `write_bytes` and does not change
  the file size. Dirty pages dropped before they reach the disk (a file cut
  short or deleted) are counted separately, in `cancelled_write_bytes`
  (`mm/page-writeback.c:2656`).

So file growth is a lower bound of writing, exact only for files that are
written once at the end and never rewritten. The gap between growth and
`write_bytes` is the rewriting in place, plus page rounding.

## 2. How each postfiatd file is written

| File | Opened and written how | What you see from outside |
| --- | --- | --- |
| `debug.log` | a C++ output stream in append mode (`src/libxrpl/basics/Log.cpp:87`); log rotation closes and reopens the same path (`Log.cpp:213`) | append flag set; `pos` = size; growth = bytes written. After `logrotate` the path points at a new inode |
| `ledger.db`, `transaction.db` (SQLite, names at `src/xrpld/app/main/DBInit.h:43`, `:70`) | journal mode WAL and `synchronous=normal` by default (`src/xrpld/core/detail/DatabaseCon.cpp:128`, `:129`), 4096-byte pages (`DatabaseCon.cpp:252`). Changes go to the `-wal` file first; a checkpoint later copies pages into the database file | the database file is rewritten in place and rarely grows; its writes are invisible as growth |
| `ledger.db-wal`, `transaction.db-wal` | one frame per changed page: a 24-byte header and the page (`src/wal.c:477` in SQLite), after a 32-byte file header (`wal.c:480`). When a commit leaves 1000 or more frames in the WAL the node schedules a passive checkpoint (`src/xrpld/core/detail/SociDB.cpp:40`, `:317`, `:280`). Once everything is copied and no reader is in the way, the next writer starts the WAL again from its beginning (`wal.c:2330`), and because both databases set `journal_size_limit` to 1,582,080 bytes (`DatabaseCon.cpp:249`, `:253`, `:269`) the file is cut to that size at that moment (`wal.c:511`, `:4173`, `:4176`) | a saw-tooth: grows to about 1000 frames (32 + 1000 x 4120 = 4,120,032 bytes), drops to 1,582,080, grows again. The first 1,582,080 bytes of each cycle overwrite old frames and are invisible as growth |
| `ledger.db-shm`, `transaction.db-shm` | the WAL index, shared memory mapped from a file in 32 KiB pieces (`src/os_unix.c:4504` in SQLite) | fixed size; changed through memory, not through write calls |
| `wallet.db`, `state.db`, `peerfinder.sqlite` (`DBInit.h:105`) | SQLite as well; small and seldom written | no growth expected |
| `nudb.dat` (node store data, name at `src/xrpld/nodestore/backend/NuDBFactory.cpp:133`) | opened in NuDB's append mode (`include/nudb/impl/basic_store.ipp:141`), which is read-write plus `O_APPEND` (`include/nudb/impl/posix_file.ipp:225`, `:228`); every write is a `pwrite()` (`posix_file.ipp:155`). A commit appends the new records (`basic_store.ipp:626`) | append flag set, `pos` 0, size grows by exactly what was written |
| `nudb.key` (`NuDBFactory.cpp:134`) | opened read-write without append (`basic_store.ipp:144`); a commit writes changed hash buckets back at their own offsets (`basic_store.ipp:729`) | mostly rewritten in place; grows by whole buckets when the table is extended |
| `nudb.log` (`NuDBFactory.cpp:135`) | created in append mode (`basic_store.ipp:147`); a commit first saves the buckets it is about to change here (`basic_store.ipp:702`), and when data and key files are safe it cuts the file back to zero (`basic_store.ipp:744`, through `ftruncate`, `posix_file.ipp:192`) | size 0 whenever you look, unless you catch a commit in flight; its writes are invisible as growth |

The node store is rotated by online delete: when enough ledgers have passed
(`src/xrpld/app/misc/SHAMapStoreImp.cpp:331`) the node copies the current
state tree into the writable store (`SHAMapStoreImp.cpp:355`), a new store is created
(`SHAMapStoreImp.cpp:399`) and swapped in (`SHAMapStoreImp.cpp:409`): the old
archive is marked for deletion, the writable store becomes the archive and the
new one becomes writable (`src/xrpld/nodestore/detail/DatabaseRotatingImp.cpp:63`,
`:64`, `:66`, `:69`). From outside this is three descriptors closed and three
opened under a new directory name.

## 3. What the collector reads and what the tool makes of it

`host-collect.sh` takes N samples. In each it reads `/proc/PID/io`, then every
descriptor (link target, `fdinfo` position and flags, and for descriptors that
point at a path one `stat` through the link), then `/proc/PID/io` again, then
the validated ledger number. Sockets, pipes and anonymous inodes are printed
by kind only. It writes nothing on the host.

`filewrites.py` identifies a file by device and inode, not by path or
descriptor number, so a rotated log or a reopened file is not mistaken for the
old one. For each file it takes the size and block count at every sighting and
adds up the steps between one sighting and the next:

- `grown`: sum of the upward size steps; `shrunk`: sum of the downward ones;
  `net` = `grown` - `shrunk`. A WAL that went up 2 MB, was cut by 2.4 MB and
  went up 1 MB again has `grown` 3 MB, which is what was written past the old
  end, and `net` 0.6 MB.
- `alloc_grown`, `alloc_net`: the same from the block counts, times 512.
- `pos_delta`: change of the position, for append-flag files only.
- `life`: `persistent` (in the first and the last sample), `opened`, `closed`,
  `transient`. A path that had two inodes is counted in `replaced_paths`.

Files are grouped by kind from the path alone (`debug.log` and other `*.log`:
log; `*.db`, `*.sqlite`: sqlite-db; `*-wal`, `*-shm`, `*-journal`; `nudb.dat`,
`nudb.key`, `nudb.log`; `/dev/...`: device, left out of every total).

Reconciliation: `visible_pct` = total `grown` / change of the process
`write_bytes`; `not_visible` is the rest. Because the files are read between
the two readings of `/proc/PID/io` in each sample, the tool also gives the
share against the smallest and largest `write_bytes` change that the readings
allow (`visible_pct_lo`, `visible_pct_hi`). `write_bytes_of_wchar_pct`
compares the two process counters; it is not a file figure, since `wchar`
includes network sends.

Eight graded checks say whether the measurement can be trusted, not whether
the amount of writing is healthy:

| Check | OK | WATCH | UNKNOWN |
| --- | --- | --- | --- |
| `complete` | all samples, end line, every line readable | | anything missing or unreadable |
| `restart` | container start time and restart count equal before and after | | differ or missing |
| `counters` | no process counter went backward | | one did |
| `descriptors` | no descriptor vanished while being read | some did | |
| `stable_set` | every file was open in the first and the last sample | files opened or closed in the window: their growth covers only the time they were seen | |
| `append` | every append-flag descriptor's position is at or below the size | a position past the size (file cut short between two reads) | |
| `coverage` | total growth is not above the largest `write_bytes` change | growth above it: files extended without dirtying pages, or by another process | |
| `ledgers` | the validated ledger number advanced | | missing or not advancing (per-ledger figures are n/a) |

The overall grade is the worst one; exit code 0 OK, 1 WATCH, 3 UNKNOWN.

## 4. What an operator can take from it

- **Disk space** follows `net`, and on a node with online delete only
  `debug.log` and the writable `nudb.dat` and `nudb.key` grow steadily; the
  WALs saw-tooth inside about 4.1 MB each and the SQLite databases stay put.
  The node store's growth is given back at each rotation, the log's at each
  `logrotate`.
- **Device wear and I/O load** follow `write_bytes`, not growth. Expect well
  under half of it to show as growth: the rest is the SQLite databases and
  WAL starts being rewritten in place, NuDB key buckets, the NuDB log, and
  page rounding.
- **A file's `pos` is useful only for `debug.log`.** Everything else is
  written with `pwrite()`.
- **To split the invisible part by file** you need tracing (for example
  `strace -f -e trace=pwrite64,write -p PID` for a few seconds, or block-layer
  tracing). That attaches to the validator and slows it; this note and its
  tools deliberately do not do it.

## 5. Limits

- Sizes are sampled. Growth and a cut that both happen between two samples
  cancel out and are not seen; `nudb.log` is the standing example, and a WAL
  cut is seen only as a net step. Shorter intervals see more.
- A file opened and closed between two samples is never seen.
- Growth is attributed to the file, not to the process: another process
  appending to the same file would be counted. On a validator in its own
  container nothing else writes these files, apart from `logrotate` renaming
  the log.
- Block counts depend on the file system (delayed allocation, preallocation);
  they are shown but not graded.
- The kinds come from the path names postfiatd 1.0.9 uses.
- Section 2 is read from the sources at the tags; only what the sample run
  shows was seen live (see `sample-run/REPORT.md`).
