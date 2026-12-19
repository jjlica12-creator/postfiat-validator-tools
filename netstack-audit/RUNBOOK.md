# Runbook: network-stack audit findings

Run: `collect` (with `--netns-pid` for a containerized validator), then `build`. Read the lines
that are not PASS. Everything below is read-only unless it says **change**; plan a change like
any other maintenance and do not restart the validator to "clear" a counter.

First, for any finding: run it again a few minutes later. An interval finding that does not
repeat was a burst; a boot finding only tells you it happened at some time since boot.

| Check | What it means | Look at (read-only) | If it persists |
| --- | --- | --- | --- |
| `scope.tcp_coverage` WARN | The TCP counters read are not the validator's (it has its own network namespace) | `docker inspect -f '{{.HostConfig.NetworkMode}}'` | Collect again with `--netns-pid`. No fault by itself |
| `*.tcp.retrans_interval` / `_boot` WARN | 1 to 5 % of sent segments are resent: loss or delay on the path | `nic.*` lines (local loss?), `ss -ti` for per-peer `retrans` and `rto`, the provider's status page | One peer: nothing to do. Many peers: ask the provider about the link or the instance; compare with another host in the same region |
| same, FAIL | Above 5 %: expect slow ledger sync and dropped peers | same, plus the validator's peer count and ledger age | Treat as an incident: provider ticket; consider moving the instance. Do not raise buffers as a first step |
| `*.tcp.listen_interval` WARN / FAIL | Connection attempts were dropped at a listening socket, usually a full accept queue | `ss -ltn` (Recv-Q against Send-Q per port), `somaxconn` lines | Port is the peer port and the process is busy: look at CPU and load first. Queue simply too small: **change** `somaxconn` (and the application's backlog) in a maintenance window |
| `*.tcp.queue_drops_interval` | Segments dropped because a socket's queue or buffer was full: the process reads too slowly | CPU steal and load, `tcp.mem_usage`, `softnet.*` | Fix the CPU shortage first. Only then consider larger `tcp_rmem` (**change**) |
| `*.tcp.in_errors_interval` | Corrupt segments arrived | `nic.*.interval`, `rx_crc_errors_delta` in `interfaces` | Persisting on a cloud instance: provider ticket |
| `tcp.memory_events_interval` WARN | TCP reached its memory pressure mark | `tcp.mem_usage`, free memory on the host | Find what holds the memory (many sockets with unread data, or the host is short of RAM in general) |
| same, FAIL | Connections were aborted for lack of socket memory | same, and `dmesg` for "out of memory" lines | Incident: free memory on the host; see the host's OOM runbook. Raising `tcp_mem` on a host that is out of RAM does not help |
| `tcp.mem_usage` WARN / FAIL | TCP buffers use most of the allowed pages | `sock_tcp_alloc`, `sock_tcp_inuse` in `metrics` | As above |
| `tcp.orphans` | Many closed-but-unfinished connections | `ss -s` | Usually a flood of half-closed connections; check the firewall and peer limits |
| `*.udp.errors_interval` | Datagrams dropped (mostly full receive buffer) | which process uses UDP: `ss -lun` (DNS resolver, NTP) | Time sync or DNS at risk: check those services |
| `*.ip.discards_interval` | Packets dropped at the IP layer (no memory, no route, bad header) | per-counter `_delta` fields under `metrics` (`ip_OutNoRoutes_delta` etc.) | `OutNoRoutes`: routing or a removed Docker network. `InDiscards`: memory |
| `softnet.dropped_interval` | The kernel's per-CPU input queue overflowed: packets lost before any protocol saw them | CPU use of `ksoftirqd`, steal time | CPU is the problem. A larger `netdev_max_backlog` (**change**) only hides short bursts |
| `softnet.time_squeeze_interval` | Packet processing often ran out of its budget | same | Informational below the FAIL limit; with drops, see the line above |
| `conntrack.usage` WARN | Tracking table above 70 % | `conntrack_count_peak`, `conntrack_max` in `metrics` | Find the source of the connections (scan, flood, a looping client). A full table drops new connections for every service on the host |
| same, FAIL | Above 90 %: new connections are about to fail | same, `dmesg` for "table full" | Incident: block the source at the provider firewall; raising `nf_conntrack_max` (**change**) is the stopgap |
| `*.sysctl.somaxconn`, `tcp_max_syn_backlog` | Setting below the usual value | the host's sysctl files | **Change** in a maintenance window; for a container, set it on the container (it has its own value) |
| `*.sysctl.tcp_syncookies` WARN | SYN cookies are off | same | **Change**: turn on unless there is a known reason |
| `nic.<name>.state` FAIL | A physical interface is not up | `ip -br link` | If the validator still has peers, it is a spare interface: add it to `ignore_interfaces` |
| `nic.<name>.interval` / `.boot` | Errors or drops on an interface | the `_delta` and `_boot` fields for that interface: `rx_missed_errors`, `rx_fifo_errors` (host too slow), `rx_crc_errors` (link), `tx_dropped` | Physical interface on a cloud instance: provider ticket with the numbers. Unused bridge (for example `docker0` with no container) with a handful of drops and no packets: harmless; add it to `ignore_interfaces` to silence it |
| `sample.interval` WARN | The second sample was late: the host was too busy to wake the tool on time | load, steal | Rates are still correct (they use the real interval) |
| any UNKNOWN | Data missing, a counter went backwards, or a reboot or container restart fell between the samples | `detail` of the check | Run again. Still UNKNOWN: the file is not readable on this kernel or without root; say so rather than treating it as healthy |

Escalation order when several lines fire at once: interface errors and softnet drops first
(everything above them suffers), then memory, then retransmissions and queues.
