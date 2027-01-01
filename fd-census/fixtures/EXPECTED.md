# The fixtures, worked by hand

`base.expected.txt` and `mini.expected.txt` were typed from this working
before the tool was run on the fixtures.

## base.txt (4 samples, soft limit 40, everything readable)

Descriptors per sample (number: what):

| Sample | Open | Total |
| --- | --- | --- |
| 1 | 0 chr, 1 pipe, 3 file state.db, 4 5 9 sockets (501 502 503), 6 epoll, 7 timerfd, 8 file nudb.dat | 9 |
| 2 | as 1, plus 10 socket 504 and 11 file nudb.dat (another inode) | 11 |
| 3 | 5 is now socket 505 (502 closed, number reused); 8 closed; 12 pipe 701 opened | 11 |
| 4 | 12 closed; 8 is now an eventfd; 13 socket 506 opened | 12 |

- Per kind (samples 1 to 4): socket 3 4 4 5 (mean 16/4 = 4.00); file 2 3 2 2 (9/4 = 2.25); pipe 1 1 2 1 (5/4 = 1.25); epoll 1 1 1 1; eventfd 0 0 0 1 (0.25); timerfd 1; chr 1. Totals 9 11 11 12, mean 43/4 = 10.75, peak 12 in sample 4.
- Headroom: 12 of 40 = 30.00 %, free 28; of the hard limit 100, 12.00 %.
- File names: nudb.dat 1 2 1 1; state.db 1 1 1 1.
- Intervals: 2: opened 2 (socket 504, file), closed 0. 3: opened 2 (socket 505 on number 5, pipe 12), closed 2 (socket 502 on number 5, file on 8), one number reused. 4: opened 2 (eventfd on 8, socket 506), closed 1 (pipe 12); number 8 was closed an interval earlier, so it is not a reuse. Sum: opened 6, closed 3, net 3, reused 1. Per kind: socket 3 and 1, file 1 and 1, pipe 1 and 1, eventfd 1 and 0. Ledgers 160 - 100 = 60, so 6/60 = 0.100 opened per ledger.
- Elapsed: (1180000000000 - 1000000000000) / 1e9 = 180.000 s.
- Sockets minus peers: 3-2, 4-3, 4-2, 5-3 = 1 1 2 2.
- Socket list: ESTAB listed 2 3 2 4, all of them the node's except none missing (held 2 3 2 4); LISTEN 1, held 1; TIME-WAIT 0 1 0 2, held 0; UDP 1, held 0. Socket descriptors not in the list: 0 0 1 0 (505 in sample 3). List lines that are not the node's: 1, 2, 1, 3 (sample 4 has the UDP socket and two TIME-WAIT lines, both with inode 0: three lines, not two).
- Epoll: registrations 3 4 4 6. Registered but not open: 0 0 1 0 (13 in sample 3). Sockets not registered: 1 (9), 1 (9), 2 (9 and 10), 1 (9).
- Host: allocated 200 210 205 220; node share in the last sample 12/220 = 5.4545 → 5.45 %.
- Every check OK: growth 12 - 9 = 3; span of sockets minus peers 1; at most 1 descriptor not listed; at most 1 stale registration; 220 of 1000 allocated.

## mini.txt (2 samples of an announced 3, most inputs missing)

- Sample 1 has no limits, no file-nr, no socket list, no ledger or peer count, an epoll descriptor whose fdinfo could not be read, one descriptor that vanished while being read (`gone`), and counts 4 and 5 before and after. Sample 2 has a socket-list line without an inode and one line the tool cannot read. There is no `@container after` line.
- Three descriptors in both samples: a deleted file `old log.1` (printed `old_log.1`), an epoll descriptor and a socket. The socket on number 3 has inode 11, then 12: one closed, one opened, number reused.
- Elapsed (65000000000 - 5000000000) / 1e9 = 60.000 s. Ledgers unknown.
- Grades: run_complete WARN (2 of 3 samples, 1 unparsed line); container_unchanged UNKNOWN; listing_stable WARN; limit_read, headroom, sockets_vs_peers, socket_listing, epoll, host_table UNKNOWN; growth OK (3 - 3 = 0); deleted_files WARN. 1 OK, 3 WARN, 7 UNKNOWN: verdict WARN.
