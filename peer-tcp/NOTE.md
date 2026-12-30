# How healthy is each peer connection of my validator, and which peers carry the traffic?

A note for operators of a postfiatd node on Linux. It explains the per-connection TCP
statistics the kernel already keeps, what each one can and cannot tell you, and how the two
tools in this folder turn two or more readings into figures and a graded verdict.

Every statement about source code below is a row of [`refs.tsv`](refs.tsv) (86 rows: iproute2
v6.1.0, Linux v7.0, postfiatd v1.0.9) and `bash check-refs.sh` checks each row against the
tagged file. References are written `file:line`.

## How this differs from two neighbours in this repository

- [`netstack-audit/`](../netstack-audit/) reads the counters of a whole network namespace
  (`/proc/net/snmp`, `netstat`). It can say "segments were retransmitted" and cannot say on
  which connection.
- [`peer-overlay-health/`](../peer-overlay-health/) reads the node's own `peers` call: the
  latency the node measures with its ping messages, versions, ledger ranges. It never looks at TCP.

This folder is one level between them: one line per TCP connection, from the kernel.

## 1. Where the numbers come from

`ss -tin` asks the kernel for a `tcp_info` record per socket and prints it. To see a container's
sockets it must run inside that container's network namespace; `nsenter -t PID -n` enters the
network namespace only, so the `ss` binary is the host's and nothing runs inside the container.
Nothing is sent on the network and no socket is touched: the kernel copies fields it already has.

Two things about the printed line matter before reading any field:

1. **A field whose value is zero is not printed.** `ss` prints `bytes_retrans` only inside
   `if (s->bytes_retrans)` (`ss.c:2638`), the three time fields only inside `if (s->busy_time)`
   (`ss.c:2706`), `retrans:` only when one of its two numbers is non-zero (`ss.c:2720`), and
   so on for `bytes_sent` (`ss.c:2636`). A missing field is a zero, not missing data. The
   analyzer reads it that way.
2. **Units differ per field.** Times the kernel keeps in microseconds are divided by 1000
   (`ss.c:3095`, `ss.c:3176`), so `rtt` and `minrtt` are milliseconds with decimals; `busy`,
   `rwnd_limited` and `sndbuf_limited` are whole milliseconds (`ss.c:2707`); `lastrcv` is
   milliseconds (`tcp.c:4326`).

## 2. The fields, one by one

| Printed | Kernel source | What it is | Counter or reading |
| --- | --- | --- | --- |
| `Recv-Q` (first column) | `rcv_nxt - copied_seq` (`tcp_diag.c:32`) | bytes received and not yet read by the program | reading |
| `Send-Q` (second column) | `write_seq - snd_una` (`tcp_diag.c:34`) | bytes written by the program and not yet acknowledged by the peer; includes data in flight, so it is often above zero on a healthy link | reading |
| `rtt:A/B` | `srtt_us >> 3`, `mdev_us >> 2` (`tcp.c:4331`, `tcp.c:4332`) | smoothed round-trip time A and its mean deviation B, ms | reading |
| `minrtt` | `tcp_min_rtt()` (`tcp.c:4352`) | lowest round-trip time the kernel currently holds for the connection: close to the path with no queueing | reading |
| `rto` | `icsk_rto` (`tcp.c:4312`) | current retransmission timer, ms; not printed at its start value of 3 s (`ss.c:3091`) | reading |
| `cwnd` | `ss.c:2632` | congestion window in segments | reading |
| `bytes_sent` | `tp->bytes_sent` (`tcp.c:4361`), raised on every transmission, retransmissions too (`tcp_output.c:1672`) | payload bytes sent, retransmissions included | counter, 64 bit |
| `bytes_retrans` | `tp->bytes_retrans` (`tcp.c:4362`, `tcp_output.c:3652`) | payload bytes sent again | counter, 64 bit |
| `bytes_acked` | `tp->bytes_acked` (`tcp.c:4341`, `tcp_input.c:3913`) | payload bytes the peer has acknowledged | counter, 64 bit |
| `bytes_received` | `tp->bytes_received` (`tcp.c:4342`, `tcp_input.c:3941`) | payload bytes received in order | counter, 64 bit |
| `segs_out`, `data_segs_out` | `tcp.c:4346`; 32 bit (`include/linux/tcp.h:257`) | segments sent, all and those with payload | counter, 32 bit |
| `retrans:A/B` | A segments retransmitted and not yet acknowledged; B `tp->total_retrans` (`tcp.c:4339`, `tcp_output.c:3651`) | B is the lifetime count of retransmitted segments | B counter, 32 bit (`include/linux/tcp.h:456`) |
| `lastrcv` | `now - lrcvtime` (`tcp.c:4326`) | ms since data last arrived | reading |
| `busy` | `tcpi_busy_time` (`tcp.c:4238`; `tcp.h:303`) | time the connection had data to send | counter |
| `rwnd_limited` | `tcp.c:4239`; `tcp.h:304` | part of `busy` when sending was held back by the peer's receive window: the peer's program reads too slowly | counter |
| `sndbuf_limited` | `tcp.c:4240`; `tcp.h:305` | part of `busy` when the local send buffer was full | counter |
| `send Nbps` | computed by `ss` from `cwnd * mss / rtt` (`ss.c:3156`) | an upper estimate, not a measurement | reading |
| `delivery_rate`, `app_limited` | `tcp.c:4355`, `ss.c:2698`, `ss.c:2704` | the most recent delivery-rate sample; with `app_limited` the program, not the network, set the pace, so the rate can be far below what the link could carry | reading |

The percentage `ss` prints in brackets after `rwnd_limited` and `sndbuf_limited` is a share of
`busy` since the connection opened (`ss.c:2709`), not of the time you watched. The analyzer
ignores it and divides the change of the counter by the watched time.

## 3. What can be concluded, and what cannot

- **Retransmission share** = change of `bytes_retrans` / change of `bytes_sent`. Both counters
  rise together on a retransmission (`tcp_output.c:1672`, `tcp_output.c:3652`), so the share
  cannot exceed 100 %. It measures loss (or spurious timeouts) on the way *out*. Loss on the way
  *in* is counted by the peer, on its side; this node cannot see it per connection.
- **The same retransmissions are counted twice in the kernel**, per connection and per
  namespace, in adjacent lines (`tcp_output.c:3648`, `tcp_output.c:3651`). That makes a
  cross-check possible: the sum over the sampled connections can be set beside the change of
  `RetransSegs` in `/proc/PID/net/snmp` (`proc.c:154`). What the namespace has and the sum lacks
  belongs to connections that were never sampled: ones that opened and closed between two
  readings, and connection attempts that never completed. The analyzer prints both numbers and
  the share of all sent segments (`OutSegs`, `proc.c:153`) that the sampled connections explain.
- **RTT** is the kernel's own measurement from acknowledgements, on every connection, at no
  cost. It is not the latency the node reports in `peers`: that one comes from the node's ping
  message, sent every 60 s (`PeerImp.cpp:62`, `PeerImp.cpp:678`), and includes the time the
  peer's program took to answer. The node calls a peer "high latency" at 300 ms or more
  (`PeerImp.cpp:59`, `PeerImp.cpp:3664`); the analyzer uses the same 300 ms on the median of
  the sampled RTT.
- **`lastrcv`** is a reading taken at the sampling moment. A high value in one sample says that
  peer sent nothing for that long before that moment; a peer that is silent between two
  samples and speaks just before the second is not seen.
- **`rwnd_limited` above zero** points at the peer (its program is slow to read);
  **`sndbuf_limited` above zero** points at this host's send buffer. The node has its own
  defence one level up, counted in messages, not bytes: a peer whose send queue stays at 128
  messages or more (`Tuning.h:52`) for more than 4 timer intervals (`Tuning.h:46`) is
  disconnected (`PeerImp.cpp:730`), and at 192 queued messages the node stops answering that
  peer's object queries (`Tuning.h:49`).
- **Inbound or outbound** is read from the ports: a connection whose local port is the peer
  port was accepted (`Door.h:272`), any other was opened by this node (`ConnectAttempt.cpp:81`).
- **Socket options:** in the six postfiatd files read for this note (`PeerImp.cpp`, `PeerImp.h`,
  `ConnectAttempt.cpp`, `OverlayImpl.cpp`, `Port.cpp`, `Door.h`) the only `set_option` call is
  `reuse_address` on the listening socket (`Door.h:256`). Whether the libraries underneath set
  others was not checked. The congestion control shown in the first word of the line (`cubic`
  on the host of the sample run) is therefore the host's default, and so are the buffer sizes.
- **Not available from these fields:** which messages were sent, bytes per message type, and
  anything about the peer's side of the connection.

## 4. Counters end with their connection

Every counter above starts at zero when a connection opens and is gone when it closes. So:

- A connection seen in the first and in the last sample gives exact changes for the window.
- A connection that opened or closed inside the window is counted from its first to its last
  sample. Its traffic before the first or after the last sample it appears in is missed, so
  totals that include such connections are lower bounds. The analyzer marks each connection
  `stable`, `opened`, `closed` or `brief`.
- If the same peer address and both ports show a counter lower than in the sample before, the
  connection was replaced by a new one with the same ports, or a 32-bit counter wrapped. The
  analyzer does not guess: that connection gets no figures and the run is graded UNKNOWN.

## 5. The tools

| File | What it does |
| --- | --- |
| `host-collect.sh` | read-only collector, prints to stdout: per sample the joined `ss -Htin` line of every established connection with **addresses replaced by labels** (`peer01`, `self01`, ...), the namespace's `Tcp` counters, the interface counters and the validated ledger number; the container's `StartedAt` and `RestartCount` before and after |
| `peertcp.py` | analyzer: per connection and in total bytes each way, per validated ledger, shares, retransmission share, RTT spread, time limited, connections opened and closed, the namespace cross-check, 13 graded checks and a verdict |
| `recount.awk`, `compare.sh` | the main figures again in awk, sharing no code with the analyzer, and a figure-by-figure comparison |
| `selftest.py`, `fixtures/` | checks against a hand-worked fixture ([`fixtures/EXPECTED.md`](fixtures/EXPECTED.md)), every limit at the limit and just below, every UNKNOWN case, the collector on a made-up input tree |
| `mutants.py` | makes one small error at a time in the analyzer and the collector; the self-test must notice each |
| `refs.tsv`, `check-refs.sh` | the source references as data, and their check |
| `make-report.sh` | builds `REPORT.md` for a run folder |

### Addresses

The collector keeps the address-to-label table in the memory of its shell and prints labels
only. An IPv4 address shown in its IPv6 form gets the label of the plain IPv4 address. Labels
are given in order of first appearance, so `peer03` of one run is not `peer03` of another: two
runs cannot be joined by label, by design. Port numbers are kept; they are needed to tell
inbound from outbound and one connection from the next.

The table is a plain shell string (`MAP`, not an array, so the script also runs under bash 3.2),
and it is never printed; only the two counts go out, in the `@labels` line. One thing can
still put addresses on disk for a moment, and it is bash, not the script: each sample's raw
socket listing is handed to the labelling loop as a here-document. bash 5.1 and later pass a
here-document through a pipe when it fits the pipe buffer, and otherwise (and always, before
5.1) through a temporary file under `/tmp` that is unlinked as soon as it is opened. On the host
of the sample run (bash 5.2.21) a test with filler text gave a pipe up to 60,000 bytes and a
deleted temp file at 70,000; the listing of 21 connections is about 13,000 bytes, so no file was
used there. With roughly 90 or more connections, or an older bash, the raw listing would pass
through such an unlinked root-only file. If that matters to you, replace the here-document in
`main` by `sockets < <(printf '%s\n' "$out")`.

### The checks and their limits

Only the 300 ms comes from the node's source. The other limits are this tool's own choices, set
so that a quiet, healthy testnet validator passes and a clear problem does not; they are at the
top of `peertcp.py` and should be read as starting points.

| Check | OK | WARN | FAIL | UNKNOWN |
| --- | --- | --- | --- | --- |
| `input` | all announced samples, every listing succeeded, `@end` present | | | anything missing or unreadable |
| `container` | `StartedAt` and `RestartCount` equal before and after | | | changed or missing |
| `ledgers` | ledger number in every sample and moved forward | | | missing, backwards or not moved |
| `counter_resets` | none | | | a peer connection's counter went down, or it vanished and returned |
| `retrans_total` | below 0.5 % of bytes sent | 0.5 % to below 2 % | 2 % or more | no usable peer connection |
| `retrans_worst` (connections that sent 100,000 bytes or more) | below 1 % | 1 % to below 5 % | 5 % or more | |
| `silence` (largest `lastrcv`) | below 15 s | 15 s to below 60 s | 60 s or more | no peer connection |
| `peer_window` (largest `rwnd_limited` share of the time) | below 1 % | 1 % to below 10 % | 10 % or more | |
| `send_buffer` (largest `sndbuf_limited` share) | below 1 % | 1 % to below 10 % | 10 % or more | |
| `unread_data` | no connection with `Recv-Q` above zero in every sample (3 or more) | one or more | | |
| `churn` (peer connections closed in the window) | 0 or 1 | 2 to 4 | 5 or more | |
| `high_latency` | no connection with median RTT of 300 ms or more | one or more | | |
| `coverage` | sampled connections explain 90 % or more of the namespace's sent segments | below 90 % | | namespace counters missing, went down, or no segment sent |

The verdict is UNKNOWN when any check is UNKNOWN, otherwise the worst grade. Exit codes: 0 OK,
1 WARN, 2 FAIL, 3 UNKNOWN, 4 not a collection.

## 6. Limits

- Samples are readings one minute apart by default. Anything shorter than the interval can be
  missed: a short silence, a connection that lived 30 s, a burst of loss that is small against
  the minute's traffic.
- The collector reads the socket list, then the namespace counters, then the ledger number, a
  few tens of milliseconds apart. The cross-check can therefore show slightly more or less
  than 100 %.
- A line of `ss` output that starts with neither a digit nor white space would be taken as part
  of the socket line before it. `ss -H` prints no such line in the version used.
- The ledger number comes from one `server_info` call per sample on the local admin port. That
  call is itself a short TCP connection in the namespace; it is never in the established list
  at sampling time in the sample run, and it would be classed `other`, not a peer.
- The analyzer cannot tell a peer that is slow from a path that is slow. RTT, retransmissions
  and window-limited time narrow it down; they do not name a cause.
