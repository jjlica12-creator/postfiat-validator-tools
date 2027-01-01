# File descriptors of a postfiatd node: an operator note

Question: how many file descriptors does a running `postfiatd` hold, what are
they, how far is the node from its open-files limit, and how much do they
change over a short window?

Short answer: everything needed is in three places under `/proc/PID` (`fd`,
`fdinfo`, `limits`), readable without attaching anything to the node. The
limit that matters is the **soft** open-files limit: the kernel refuses a new
descriptor whose number would reach it. A quiet validator holds a few dozen
descriptors (peer sockets, listeners, the node store and SQLite files, the
log), far below the usual soft limit of 1024.

References are to Linux v7.0 (`torvalds/linux`) and postfiatd v1.0.9
(`postfiatorg/postfiatd`), as `file:line`; every one is a row of `refs.tsv`
and is checked by `check-refs.sh`. The sample run's host runs a distribution
kernel (7.0.0-1018-aws) whose source was not compared with the mainline tag.
Neighbours in this repository: `../file-writes` and `../page-cache` (which
files are written or cached), `../peer-tcp` (TCP state of each peer
connection), `../netstack-audit` (the network namespace). None of them counts
descriptors or compares them with the limit.

## 1. What the three files show

| File | What it is | Source |
| --- | --- | --- |
| `/proc/PID/fd/N` | one symbolic link per open descriptor, named by its number | the names are printed with `%u` (`fs/proc/fd.c:274`); the link target comes from the open file (`fs/proc/fd.c:174`) |
| `/proc/PID/fdinfo/N` | `pos`, `flags` (octal), `mnt_id`, `ino` of that descriptor, then lines that depend on its type | `fs/proc/fd.c:23`, `fs/proc/fd.c:57`; the close-on-exec bit is added to the flags shown (`fs/proc/fd.c:44`) |
| `/proc/PID/limits` | the process's resource limits, soft and hard | `fs/proc/base.c:631`; the row is named `Max open files` (`fs/proc/base.c:619`); an infinite limit prints as `unlimited` (`fs/proc/base.c:655`) |

What the link text looks like, and so how the collector sorts descriptors into kinds:

- a socket is `socket:[inode]` (`net/socket.c:376`), a pipe `pipe:[inode]` (`fs/pipe.c:876`);
- descriptors with no file behind them are `anon_inode:NAME` (`fs/anon_inodes.c:76`), where the name is given by whoever made them: `[eventpoll]` (`fs/eventpoll.c:2192`), `[eventfd]` (`fs/eventfd.c:404`), `[timerfd]` (`fs/timerfd.c:435`);
- anything else is a path. If the file has been unlinked while still open, the kernel appends ` (deleted)` to the path (`fs/d_path.c:256`; the comment there says this is ambiguous, since a file can really be called that).

For an epoll descriptor, `fdinfo` also lists what is registered in it, one
`tfd:` line per target descriptor with its event mask (`fs/eventpoll.c:1086`,
`fs/eventpoll.c:1087`). That shows which sockets the node's event loop is
actually waiting on.

`FDSize` in `/proc/PID/status` is the size of the descriptor table the kernel
has allocated for the process (`fs/proc/array.c:196`), not the number of open
descriptors. It only grows.

Who may read them: `limits` and `status` are world-readable. The `fd`
directory lets in the owner or a thread of the same process
(`fs/proc/fd.c:331`, `fs/proc/fd.c:343`); reading a link needs the same right
as tracing the process for reading (`fs/proc/base.c:1846`,
`fs/proc/base.c:708`), and so does `fdinfo` (`fs/proc/fd.c:94`). In practice:
root on the host, which is why the collector is run with `sudo`. Reading them
does not stop or slow the process.

## 2. How the limits apply

- **Soft limit.** A new descriptor gets the lowest free number; if that number
  would be at or past the soft limit the call fails with `EMFILE`, "Too many
  open files" (`fs/file.c:622`, `fs/file.c:592`; the comment at
  `fs/file.c:589` notes the limit is on the whole process, since threads share
  one table). `dup2` to a number at or past the limit fails the same way
  (`fs/file.c:1437`). So the limit is on the highest *number*, which equals a
  limit on the count only because numbers are reused lowest-first.
- **Hard limit.** A process may raise its own soft limit up to the hard limit
  (`kernel/sys.c:1511`). Raising the hard limit needs `CAP_SYS_RESOURCE`
  (`kernel/sys.c:1526`) and can never exceed the `fs.nr_open` sysctl
  (`kernel/sys.c:1513`, `kernel/sys.c:1514`), which defaults to 1,048,576
  (`fs/file.c:96`) and also caps the table itself (`fs/file.c:310`).
- **Kernel defaults** for a process that inherits nothing else: soft 1024, hard
  4096 (`include/asm-generic/resource.h:20`, `include/uapi/linux/fs.h:37`,
  `include/uapi/linux/fs.h:38`). What a container really gets is decided by
  whatever starts it (section 4).
- **Host-wide table.** `/proc/sys/fs/file-nr` is "allocated, unused, maximum"
  for the whole host (`fs/file_table.c:44`, `fs/file_table.c:108`). When the
  allocated count reaches `file-max`, unprivileged opens fail with `ENFILE` and
  the kernel logs `VFS: file-max limit ... reached` (`fs/file_table.c:227`,
  `fs/file_table.c:254`). On current kernels `file-max` is so large that the
  per-process limit is the one that bites.

## 3. What the node does about its limit at start

By the v1.0.9 source:

1. Early in start-up it asks for at least 1024 descriptors
   (`src/xrpld/app/main/Main.cpp:811`).
2. After the configuration is loaded it asks again for the figure
   `fdRequired()` computes (`src/xrpld/app/main/Main.cpp:826`,
   `src/xrpld/app/main/Application.cpp:1741`):
   128 for "standard handles, config file, misc I/O"
   (`src/xrpld/app/main/Application.cpp:1744`), plus twice the peer limit
   (`src/xrpld/app/main/Application.cpp:1748`; the peer limit is the
   configured maximum number of peers, `src/xrpld/overlay/detail/OverlayImpl.cpp:770`,
   `src/xrpld/overlay/detail/OverlayImpl.cpp:772`), plus the node store's
   need, at least 5 (`src/xrpld/app/main/Application.cpp:1752`), plus for
   every configured port its `limit` or 256, whichever is larger
   (`src/xrpld/app/main/Application.cpp:1757`; `limit` is the port's
   connection limit from the config, "unlimited" by default,
   `src/libxrpl/server/Port.cpp:265`, `src/xrpld/rpc/detail/ServerHandler.cpp:1140`,
   enforced at `src/xrpld/rpc/detail/ServerHandler.cpp:182`). The result is
   never below 1024 (`src/xrpld/app/main/Application.cpp:1760`).
3. The node store's need: a NuDB backend says 3
   (`src/xrpld/nodestore/backend/NuDBFactory.cpp:362`), and with online delete
   there are two backends, the writable one and the archive
   (`src/xrpld/nodestore/detail/DatabaseRotatingImp.cpp:40`,
   `src/xrpld/nodestore/detail/DatabaseRotatingImp.cpp:42`,
   `src/xrpld/app/misc/SHAMapStoreImp.cpp:205`,
   `src/xrpld/app/misc/SHAMapStoreImp.cpp:245`): 6 in all.
4. `adjustDescriptorLimit` (`src/xrpld/app/main/Main.cpp:73`) reads the
   current limit (`src/xrpld/app/main/Main.cpp:81`; an infinite soft limit is
   accepted as enough, `src/xrpld/app/main/Main.cpp:84`). If the soft limit is
   below the need (`src/xrpld/app/main/Main.cpp:89`) it sets the soft limit to
   exactly the need (`src/xrpld/app/main/Main.cpp:94`,
   `src/xrpld/app/main/Main.cpp:96`); it never lowers it and never asks for
   more than it computed. If that fails the node logs `Insufficient number of
   file descriptors` and does not start (`src/xrpld/app/main/Main.cpp:101`,
   `src/xrpld/app/main/Main.cpp:103`).
5. All of that sits inside `#ifdef RLIMIT_NOFILE`
   (`src/xrpld/app/main/Main.cpp:75`). `Main.cpp` does not include
   `<sys/resource.h>` itself; whether the macro is defined there depends on
   what its other includes (for example `src/xrpld/app/main/Main.cpp:36`)
   bring in. If it is not defined, the function does nothing and reports
   success. Which of the two holds for the released binary was not
   determined here (see the sample report, finding 6).

Worked example, by the formula only: 21 peers, a rotating NuDB store and four
ports without a `limit` give 128 + 2 x 21 + 6 + 4 x 256 = 1200.

## 4. Where a container's limit comes from

The node inherits its limits from the process that starts it. Under Docker
that is the container runtime, unless the container was created with its own
`--ulimit nofile=...` (shown by `docker inspect -f '{{json .HostConfig.Ulimits}}'`).
On a systemd host the runtime's own limits come from its service unit
(`systemctl show containerd -p LimitNOFILE -p LimitNOFILESoft`). These are
host facts, not kernel or postfiatd source, so they are reported per run and
not referenced here.

## 5. How the tool counts and grades

The collector prints, per sample, one `f` line per descriptor (number, kind,
an id, flags, and for files the file name only), the epoll registrations, the
limits, `FDSize`, `file-nr`, the sockets of the node's network namespace as
`ss` lists them (inode, type and state only), and the ledger number and peer
count from one `server_info` call.

- **The same descriptor** in two samples is the same number, kind and id (the
  socket or pipe inode, or mount id and inode for a file). A number that now
  points at another socket counts as one closed and one opened, and as a
  reused number.
- **Headroom** is the highest count in any sample against the soft limit of
  the last sample.
- **Sockets against peers**: socket descriptors minus the peer count of the
  same sample should be a small constant (listeners and the like).
- **Socket list**: every socket descriptor of the node should appear in the
  namespace's socket list by inode. The list can hold more (sockets of other
  processes in the namespace, sockets in TIME-WAIT, whose inode shows as 0).

| Check | OK when | WARN when | UNKNOWN when |
| --- | --- | --- | --- |
| `run_complete` | all announced samples, in order, `@begin` and `@end`, no unparsed line | otherwise | never |
| `container_unchanged` | container start time and restart count equal before and after | they differ | a line is missing |
| `listing_stable` | in every sample the listing was the same size before and after it was read, and no descriptor vanished while being read | otherwise | a sample has no listing |
| `limit_read` | the limits were read in every sample and did not change | they changed | a sample has no limits |
| `headroom` | peak below 50 % of the soft limit | 50 % or more | no limit, no listing, or a soft limit that is not a number (`unlimited`) |
| `growth` | last total minus first total is at most 8 | more | fewer than two listed samples |
| `sockets_vs_peers` | sockets minus peers is never negative and varies by at most 4 | otherwise | a sample has no peer count or no listing |
| `socket_listing` | at most 2 socket descriptors missing from the namespace list in any sample | more | no socket list, or a line without an inode |
| `epoll` | at most 2 registered targets that are not open descriptors in any sample | more | no epoll descriptor, or one whose `fdinfo` could not be read |
| `deleted_files` | no deleted file is held open | one or more | a sample has no listing |
| `host_table` | host allocation below 50 % of `file-max` | 50 % or more | `file-nr` or `file-max` not read |

The verdict is WARN if any check is WARN, else UNKNOWN if any is UNKNOWN,
else OK. The numbers (50 %, 8, 4, 2) are this tool's working values, not
kernel or postfiatd constants. The allowance of 2 is for descriptors that
open or close while one sample is being read: the listing, the epoll lines and
the socket list are read one after another, not at one instant.

## 6. What this cannot tell

- One sample a minute: a descriptor opened and closed between two samples is
  never seen, and neither is a short peak. A collector with a shorter interval
  sees more; only tracing sees everything, and tracing attaches to the node.
- Which connection a socket is. Addresses are deliberately not collected; use
  `../peer-tcp` for per-connection figures.
- Why a descriptor is open. The kind and the file name are usually enough for
  a node (`nudb.dat`, `transaction.db-wal`), but an anonymous descriptor says
  nothing about its purpose.
- The collector's own `server_info` call opens one connection to the node per
  sample, after the listing has been read; it can show up in the next sample's
  socket list as a closed connection, not as a descriptor.
- A file that is open and whose path ends in ` (deleted)` for real would be
  counted as deleted (section 1).
- A descriptor that points at the root directory prints an empty name; the
  tool reads it as `/`.
