# How the expected outputs were worked

`base.txt` was typed by hand. `busy.txt` was written by a short throw-away
script from a hand-made list of sockets (so that each socket's lines are the
same in both samples); the file in this folder is the input, the script is not
kept. Both expected files were typed by hand from the working below, before the
tool was run on the fixtures.

## base.txt (three samples, every check OK)

Sockets: the daemon's UDP socket (inode 90), its MPTCP listener (91) with the
TCP subflow line (91, `sub=1`, no holder line), its netlink socket (89); the
node's listeners 101 (loopback 5005), 102 (own address 2559), 103 (IPv6
loopback 50051); connections 201 and 202 in sample 1.

| sample | what changes | tcp4 | listed | tw | estab | noino | node descriptors | new | closed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | | 101, 102, 91 sub, 201, 202 = 5 | 5 + 1 tcp6 + 1 udp + 1 mptcp + 1 netlink = 9 | 0 | 2 | 0 | 101, 102, 103, 201, 202 = 5 | 0 | 0 |
| 2 | 203 arrives, one TIME-WAIT line | 6 | 10 | 1 | 3 | 0 | 6 | 1 | 0 |
| 3 | 202 gone, 204 arrives in CLOSE-WAIT, one closed connection without inode (FIN-WAIT-1) | 101, 102, 91 sub, 201, 203, 204, the one without inode = 7 | 11 | 0 | 201, 203, 204 = 3 | 1 | 101, 102, 103, 201, 203, 204 = 6 | 1 | 1 |

Counters are set equal to these in every sample. Open counters: active 100 to
101, passive 50 to 52, failed 10 to 11, so opened = 1 + 2 = 3, failed 1, first
seen later 2 (203 and 204), unseen 3 - 1 - 2 = 0. Window: 1120.5 s - 1000 s =
120.500 s. Socket rows: eleven (nine from sample 1 in file order, then 203 and
204). The node holds seven rows (three listeners, four connections), the daemon
three (two listeners, one other).

## busy.txt (two samples, every warning)

Per sample, outside TIME-WAIT: tcp4 = 8, tcp6 = 2, udp4 = 2, udp6 = 1, raw4 = 1,
mptcp = 1, other = 3 (two netlink, one unix), so listed = 18 in both.

* sample 1: two TIME-WAIT lines (kernel counter says 3: one difference); a
  connection in SYN-SENT (205) and an accepted one without inode, so estab =
  201, 202 and that one = 3; node descriptors on listed sockets: 95, 102, 101,
  201, 202, 205, 103, 104, 97 with one each and the unix socket 120 with two =
  11, against 13 in the `p` line (gap 2); `sockets: used` 20 against 18 (2).
* sample 2: one TIME-WAIT line; 205 and the inode-less one are gone, 206 and
  207 arrive, so estab = 4 against a counter of 5 (one difference), new = 2,
  closed = 1; node descriptors 12 against 12; `sockets: used` 19 against 18 (1).
* both samples: inode 96 (IPv6 UDP) has no holder; inode 95 is held by the node
  and by `helper` (shared); holders outside: 90, the MPTCP 91 and 89 by
  `dockerd` (expected) and 110 by `sshd` (not expected); wildcard listeners:
  udp 5353, udp 546, tcp 2559, tcp 5005, tcp 6006, raw icmp = 6.
* open counters: active 500 to 504, passive 300 to 303, failed 40 to 41: opened
  7, failed 1, first seen later 2, unseen 4.
* the restart count goes from 0 to 1.

Rows: seventeen from sample 1, then 206 and 207. The node holds twelve (six
listeners: 95, 102, 101, 103, 104, 97; five connections: 201, 202, 205, 206,
207; one other: 120), `dockerd` three, `helper` two (95 and the netlink socket
88), `sshd` one.
