# sock-census

Which sockets exist in the network namespace of a validator's container, and
which process holds each one? A short operator note with checked source
references, a read-only collector that lists the namespace's sockets and walks
every process's descriptors on the host, and a small tool that attributes each
socket to its holder, says which holders are outside the container, and
reconciles the list with the kernel's own counters. Neighbours: `../fd-census`
lists only the node's descriptors, `../peer-tcp` measures TCP quality per peer
connection, `../peerport-audit` looks at the ports from outside,
`../netstack-audit` reads the namespace's counters, `../proc-census` lists the
processes of the container's cgroup. This one starts from the namespace and
finds holders wherever they run.

| File | What it is |
| --- | --- |
| `NOTE.md` | how a socket is tied to a namespace and a descriptor to a process; why the Docker daemon holds sockets inside the container's namespace and why its resolver listener counts twice (MPTCP); what a wildcard bind inside a container means; the kernel counters the list is checked against; what sampling misses; the ten checks |
| `refs.tsv`, `check-refs.sh` | the note's references as data (tag, repository, path, line, text), checked against the files at Linux v7.0, iproute2 v6.1.0, moby docker-v29.1.3, Go go1.24.4 and postfiatd v1.0.9 |
| `host-collect.py` | read-only collector: per sample the TCP, UDP, raw and MPTCP sockets (`ss` in the namespace), the netlink, unix and packet sockets (`/proc/PID/net`), the holders of each (every `socket:[inode]` link under `/proc/*/fd`), `sockstat`, `sockstat6` and the Tcp counters. Prints to standard output, writes nothing, stores no address: an address becomes a class or a label |
| `sockcensus.py` | reads the collector's text; prints one line per sample, socket, holder and listener, the open/close bound and ten grades (OK, WARN, UNKNOWN; a missing input is never OK) |
| `recount.awk`, `compare.sh` | independent awk recount and a figure-by-figure comparison with the tool |
| `fixtures/` | `base.txt` (three samples, every check OK) and `busy.txt` (two samples, every warning), their expected outputs, and `EXPECTED.md`, the working behind them |
| `selftest.py` | every value of the two expected outputs, one change at a time to the base fixture with the grades that must follow, options and exit codes, the collector on a stand-in machine (including that no address and no unix-socket path reaches the output), the recount |
| `mutants.py` | error injection: one small fault per run in the tool, the collector or the recount; each must make the self-test report a failed check |
| `side-checks.sh` | three one-off read-only looks behind the sample report (versions, the resolver's two lines with one inode, the daemon's descriptors against both namespaces' lists) |
| `make-report.sh` | builds `REPORT.md` for a run folder: inputs and hashes, the tool's output, the per-socket table, the recount, the reconciliation from raw lines, the first sample and every later line that differs from it |
| `sample-run/` | one live 15-minute run on a testnet validator: `collect.txt`, the host's hash line, `REPORT.md` and the complete check outputs |

## Use

```
ssh HOST 'sudo python3 - 16 60' < host-collect.py > collect.txt 2> collect.err
python3 sockcensus.py collect.txt [--expect-wild 2559] [--outside-comm dockerd]
bash compare.sh collect.txt
```

The collector's arguments are the number of samples, the seconds between them
and the container's name (default `postfiatd`). It needs root on the host for
`nsenter` and for other users' `/proc/PID/fd`; it needs `ss` (iproute2) and
Python 3 there and installs nothing. `sockcensus.py` exits 0 when every check is
OK, 1 on a WARN, 2 on an UNKNOWN, 3 when it cannot read its input.

Checks: `python3 selftest.py`, `python3 mutants.py` (a few minutes),
`bash check-refs.sh` (fetches the cited files), `bash compare.sh FILE`.

## What a first run on a validator is likely to show

* three sockets held by `dockerd` from outside the container, all expected: the
  resolver's UDP socket and TCP listener on 127.0.0.11 and a netlink socket;
* the resolver's TCP listener twice, as `mptcp` and as a `tcp` line marked
  `sub=1`, when the daemon is built with Go 1.24 or later;
* `wildcard` WARN for the peer port and for any RPC or WebSocket port whose
  `ip` is the wildcard address: review them, then name them with
  `--expect-wild`;
* `coverage` WARN when anything makes short connections in the namespace
  between samples, for example health checks that call the node's RPC port.

Limits are in `NOTE.md` section 7 and in the sample report.
