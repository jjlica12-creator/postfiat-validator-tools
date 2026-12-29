## 7. Limits of this run

- One node, one 15-minute run, one rotation in it. A run without a rotation
  would show one NuDB writer thread doing nearly all of the node store writes
  and no read burst.
- The counters do not say which file a thread wrote. The `JobQueue` figure is
  SQLite and log lines together; the split was not measured.
- Grades in section 3 are about the measurement (complete, same process,
  counters moving forward, threads adding up to the process). There is no
  grade for "too much I/O": no documented limit exists to grade against.
- The 26-minute rotation interval is from thread start times in this run, not
  from the node's configuration, which was not read for this report.
- Sharing: the thread ids, the container start time and the kernel version are
  in `collect.txt`. No address, host name or key is.
