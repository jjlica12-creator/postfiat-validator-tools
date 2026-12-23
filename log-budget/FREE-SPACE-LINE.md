# The "Free pages / Free space" line is not disk space

A postfiatd node at info level writes this line on every sweep, every 10 seconds on the node
measured here:

```
2026-Dec-22 21:00:09.178505233 UTC SQLiteDatabaseImp:NFO Transaction DB pathname: /var/lib/postfiatd/db/transaction.db; file size: 1499136 bytes; SQLite page size: 4096 bytes; Free pages: 4294966928; Free space: 17592184537088 bytes; Note that this does not take into account available disk space.
```

"Free space: 17592184537088 bytes" is 17.59 TB (16 TiB). The disk of that host holds 80 GB. The
figure is how far the SQLite file could still grow before it reaches SQLite's own page limit.
It says nothing about the disk, as the last sentence of the line itself notes.

## Field by field

Source: postfiatd tag `v1.0.9` (commit `32723c15e686a2088f2c83017a6ff909d93822cd`),
function `dbHasSpace` in
[`src/xrpld/app/rdb/backend/detail/Node.cpp`, lines 1301-1364](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/rdb/backend/detail/Node.cpp#L1301-L1364).

| Field | Logged value | Where it comes from |
| --- | --- | --- |
| `Transaction DB pathname` | `/var/lib/postfiatd/db/transaction.db` | the configured database folder plus `transaction.db` (Node.cpp 1315-1316) |
| `file size` | 1499136 bytes | size of that file on disk (1318-1319). If the size cannot be read, the node logs an error and prints 18446744073709551615 here (`value_or(-1)` on an unsigned 64-bit number, line 1344) |
| `SQLite page size` | 4096 bytes | `PRAGMA page_size`, read once per process (1327-1331). 4096 is the default the node sets ([`DatabaseCon.cpp` 252 and 268](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/core/detail/DatabaseCon.cpp#L252-L270)) |
| `Free pages` | 4294966928 | `max_page_count - page_count` as an unsigned 32-bit number (1332-1339). The node sets `max_page_count` to 4294967294 (DatabaseCon.cpp 270); `page_count` is read each time |
| `Free space` | 17592184537088 bytes | `Free pages x page size` as a 64-bit number (1340-1341) |

## The arithmetic, checked against the log

All 3,239 free-space lines in the sample file carry the same values (see
[`sample-run/REPORT.md`](sample-run/REPORT.md)); `logbudget.py` checks every distinct set:

- pages in the file: 1499136 / 4096 = 366, with no remainder
- free pages: 4294967294 - 366 = 4294966928, as logged
- free space: 4294966928 x 4096 = 17592184537088, as logged
- read the other way: free pages + pages in the file = 4294966928 + 366 = 4294967294, which is
  the `max_page_count` the source sets

## What actually stops the node

The same function makes two checks, and the sweep stops the node if either fails
([`Application.cpp` 1001-1008](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/main/Application.cpp#L1001-L1008):
`signalStop("Out of transaction DB space")`).

1. **Real disk space.** If the filesystem holding the database folder has less than 512 MB
   available, the node logs `Remaining free disk space is less than 512MB` at fatal level and
   stops (Node.cpp 1304-1311). Nothing is logged while this check passes.
2. **SQLite page limit.** If `Free space` in the line above falls below 512 MB
   (536,870,912 bytes), the node logs `Free SQLite space for transaction db is less than 512MB...`
   at fatal level and stops (1351-1360). With the values above that would need the file to grow
   to about 16 TiB.

The sweep interval is the `sweep_interval` setting, or 10 s for node size tiny up to 120 s for
huge ([`Application.cpp` 964-967](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/main/Application.cpp#L964-L967),
[`Config.cpp` 120](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/core/detail/Config.cpp#L120)).
The measured gaps were 10 s (3,237 times) and 11 s (once). The node's configuration file was
not read for this note.

## For operators

- Do not use this line to judge disk space. Use `df` on the filesystem of the database folder.
- Alert on free disk well above 512 MB. Below that, the node shuts itself down within one sweep.
- If the log folder is on the same filesystem as the database (it is on the node measured here),
  the log counts against that 512 MB. The retention budget in [`README.md`](README.md) says how
  much the log needs.
- The line costs about 298 bytes every sweep: 965,222 bytes in 9 hours here, 2.6 MB a day raw.
