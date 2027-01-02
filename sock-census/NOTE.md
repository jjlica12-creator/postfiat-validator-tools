# Who holds the sockets in a validator's network namespace

An operator note for people who run `postfiatd` in Docker. It explains what
`sock-census` reports and why `ss` gives different pictures inside and outside
the container. Every source line named here is a row of `refs.tsv`, and
`check-refs.sh` fetches the files at the named tags and checks each row.
Versions read: Linux v7.0, iproute2 v6.1.0, moby docker-v29.1.3, Go go1.24.4,
postfiatd v1.0.9.

## 1. A socket belongs to a namespace, a descriptor belongs to a process

A socket is created in the network namespace of the thread that creates it
(`net/socket.c` 1663: `__sock_create(current->nsproxy->net_ns, ...)`) and stays
there for its whole life. Nothing ties it to the process afterwards except the
file descriptor. So a process that enters a container's namespace for a moment,
creates a socket and leaves again keeps a socket "inside" the container while
running outside it. Inside the container nobody can see that process: it is in
another PID namespace and another cgroup.

Each socket has an inode on the kernel's socket filesystem. The number comes
from a global counter (`net/socket.c` 643, `fs/inode.c` 1145), and a descriptor
shows it as the link text `socket:[N]` (`net/socket.c` 376). The kernel's socket
lists carry the same number: `inet_diag` for TCP, UDP, raw and MPTCP
(`net/ipv4/inet_diag.c` 157), and the last column of `/proc/net/netlink`
(`net/netlink/af_netlink.c` 2697) and the `Inode` column of `/proc/net/unix`
(`net/unix/af_unix.c` 3535). Matching the two is how `ss -p` names a process:
it walks `/proc/*/fd`, reads each link and looks the number up
(`misc/ss.c` 667, 620, 728, 1467). `sock-census` does the same walk itself, on
the host, so that it also finds holders the container cannot see.

Two limits follow. The counter is 32 bits wide and is not promised to be unique
(`fs/inode.c` 1145), so on a long-lived host two sockets can in principle carry
one number; the tool cannot tell and would show one socket with two holders. And
a socket without a descriptor has no holder to find: a connection in TIME-WAIT,
a connection the application has closed that the kernel is still finishing, or a
connection the kernel has accepted and the application has not yet taken. `ss`
prints inode 0 for these, and the tool counts them as `noino` (`kernel_only`),
not as unheld.

`/proc/PID/net/...` shows the namespace of that process (`fs/proc/proc_net.c`
268), which is why the collector can read the container's `sockstat`, `snmp`,
`netlink`, `unix` and `packet` files from the host without entering anything.
Only `ss` has to run inside the namespace (`nsenter -t PID -n`).

## 2. What Docker keeps in the container's namespace

On a user-defined network Docker gives the container a resolver at 127.0.0.11
(`daemon/libnetwork/sandbox_dns_unix.go` 27). The daemon starts it by running a
function inside the container's namespace (`sandbox_dns_unix.go` 85,
`osl/namespace_linux.go` 328). That function opens one UDP socket and one TCP
listener on 127.0.0.11 with ports chosen by the kernel (`resolver.go` 153, 162),
and NAT rules inside the namespace send port 53 to them (`resolver_unix.go` 40).
The daemon also keeps a route-netlink socket that was opened in the namespace
(`osl/namespace_linux.go` 124).

So three descriptors of `dockerd` point into the container's namespace. `ss -p`
run on the host with `nsenter` names `dockerd`. Run inside the container it
cannot name a process for the two listeners, because there it walks the
container's `/proc`, which has no `dockerd` (this follows from how `ss` finds
holders; it was not run inside the container here).

The TCP listener is an MPTCP socket when the daemon is built with Go 1.24 or
later: listeners ask for MPTCP by default (`src/net/dial.go` 31,
`src/net/tcpsock.go` 455, `src/net/mptcpsock_linux.go` 79). The kernel then
holds two sockets for the one descriptor: the MPTCP socket, and a TCP subflow
that it creates itself (`net/mptcp/subflow.c` 1790) and attaches to the same
file (`net/mptcp/protocol.c` 3779, 3783), so both show the same inode. `ss -t`
lists only the TCP line; `ss -M` lists the other. The tool marks the TCP line
`sub=1` and puts the holder on the MPTCP line.

## 3. Wildcard binds inside a container

Which address a `postfiatd` port listens on is the `ip` of its `[port_...]`
section (`src/libxrpl/server/Port.cpp` 217). Publishing a container port on the
host's loopback (`127.0.0.1:5005:5005` in a compose file) restricts who can
reach it through the host. It does not change the bind inside: a listener on
the wildcard address takes connections on every address of the namespace
(`net/ipv4/inet_hashtables.c` 492), which includes the container's address on
the Docker network. Other containers on that network, and any process on the
host, can connect to that address directly, whatever the publish setting says.

Whether such a connection gets admin rights on an RPC or WebSocket port is a
separate test: the peer's address must be in the port's `admin` list
(`Port.cpp` 310, `src/xrpld/rpc/detail/Role.cpp` 90). The tool does not read
the node's configuration and says nothing about that list. It reports the
bind, which is the part an operator cannot see from the publish settings.

For the peer port a wildcard bind is the intended setting. Name it with
`--expect-wild PORT` and it no longer counts.

## 4. The kernel's counters the list is checked against

* `sockets: used` in `sockstat` (`net/socket.c` 3321, `net/core/sock.c` 4042)
  counts every socket of the namespace that was not created for the kernel's
  own use (`sock.c` 2316), until the socket is freed (`sock.c` 2418). An
  MPTCP subflow is created as a kernel socket and then counted after all
  (`subflow.c` 1807, `sock.c` 2387). TIME-WAIT entries are not sockets in this
  sense. The tool compares it with the number of listed sockets outside
  TIME-WAIT, over all kinds it lists; a difference is a socket that is in none
  of the lists (for example one that was created and never bound or connected).
* `TCP: inuse`, `TCP6: inuse`, `UDP`, `UDP6`, `RAW`, `RAW6` count sockets that
  are in the protocol's lookup tables, per namespace (`net/ipv4/proc.c` 61, 62,
  `net/ipv6/proc.c` 38). A TCP socket leaves them when it reaches CLOSE
  (`net/ipv4/tcp.c` 3051).
* `tw` is the number of TIME-WAIT entries of the namespace (`proc.c` 63,
  `net/ipv4/inet_timewait_sock.c` 298).
* `CurrEstab` in `snmp` counts TCP sockets in ESTABLISHED or CLOSE-WAIT
  (`tcp.c` 3039, 3057).
* `ActiveOpens` counts connection attempts started (`net/ipv4/tcp_output.c`
  4391), `PassiveOpens` connections accepted by the kernel
  (`net/ipv4/tcp_minisocks.c` 668), `AttemptFails` attempts that ended before
  they were established (`tcp.c` 5070, 5071).

## 5. What sampling can and cannot see

A sample is a list at one moment. A connection that opens and closes between
two samples is in neither. The open counters give a bound:
`opened = ActiveOpens + PassiveOpens` over the window, minus `AttemptFails`,
minus the connections first seen in a later sample, is the number that came and
went unseen (`unseen`). It is a bound, not an exact count: the counters are read
a few milliseconds after the list in each sample, a connection that is still
being attempted at the end counts as opened, and a connection the application
has not accepted yet has no inode and is not counted as seen.

Within one sample the socket list, the descriptor walk and the counters are read
one after the other, not at one instant. A socket that appears or disappears in
between shows as a one-sample difference.

## 6. The checks

| check | OK | WARN | UNKNOWN |
| --- | --- | --- | --- |
| inputs | every declared sample complete, no missing input | | a sample, a line or an input is missing |
| restart | container start time and restart count equal before and after | they differ | either is missing |
| holders | every socket with an inode has a holder | at least one has none | a list or the descriptor walk is missing, or a process could not be read |
| outside | no holder outside the container, or only the Docker daemon on its resolver and netlink sockets | any other holder outside | as above, or a holder's namespace or cgroup could not be read |
| shared | no socket held by two processes at once | at least one | as above |
| wildcard | no listener on the wildcard address except ports named with `--expect-wild` | at least one | the socket list is missing |
| sockstat | the list agrees with the eight kernel counters in every sample | a difference in any sample | a counter is missing |
| nodefds | the node's socket descriptors are exactly the listed sockets it holds | a difference in any sample | the walk is missing |
| unlisted | `sockets: used` equals the listed sockets in every sample | a difference | a list or the counter is missing |
| coverage | every connection opened in the window was seen in a sample | some were not, or the counts disagree | fewer than two samples, a gap, a counter missing or going back |

"Outside" means a holder whose cgroup or PID namespace differs from the
node's. Its network namespace is printed and not graded: a holder outside the
container is by definition in another one. The daemon's name is matched as text
(`--outside-comm`, default `dockerd`); a process that calls itself `dockerd`
passes.

A missing input never gives OK. The run's verdict is UNKNOWN if any check is
UNKNOWN, otherwise WARN if any is WARN.

## 7. What is not covered

* The tool reads one container's namespace. With host networking
  (`shares_host_net=1`) the list is the host's.
* Socket kinds listed: TCP, UDP, raw, MPTCP, netlink, unix, packet. Other
  families (for example SCTP, XDP, vsock) are not listed and would show as
  `unlisted`.
* Netlink sockets with port id 0 that no process holds are taken to be the
  kernel's own and only counted (`nl_kernel`).
* No address is stored. A remote address becomes a label (`peer1`, ...) that
  is stable within one run only, so two runs cannot be joined by peer.
* The real `Host` class of the collector (files, `docker inspect`, `nsenter`)
  is exercised by the live run, not by the self-test, which uses a stand-in.
