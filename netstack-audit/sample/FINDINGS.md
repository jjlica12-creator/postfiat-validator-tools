# Findings: run of 2026-12-19T01:39:44Z on a Post Fiat testnet validator host

postfiatd 1.0.9 in Docker (bridge network) on Ubuntu, 2 CPUs. Two samples 60.00379 s
apart; host uptime 15.30992 days. Every number here is a field of `run/result.json`
(the field name is given in backticks) or of `example-host-only/result.json` where it says so.

**Overall: WARN** (`counts`: 37 pass, 3 warn, 0 fail, 0 unknown; `not_pass`: tcp.retrans_interval, tcp.retrans_boot, nic.docker0.boot).

## The validator's own traffic (container namespace): clean

- Sent 22249 segments in the interval (`namespaces.container.metrics.tcp_out_segs_delta`),
  received 22279 (`tcp_in_segs_delta`), retransmitted 0 (`tcp_retrans_segs_delta`).
- Since the container started: 169491 of 448468371 segments retransmitted,
  0.037793 % (`tcp_retrans_pct_boot`; WARN starts above 1 %).
- Dropped connection attempts since start: 0 (`listen_drops_boot`). Queue drops, bad segments,
  memory events, UDP errors and IP discards in the interval: 0, 0, 0 / 0, 0, 0.
- 26 TCP sockets in use (`sock_tcp_inuse`). The container's own settings: `somaxconn` 4096,
  `tcp_max_syn_backlog` 256, SYN cookies 1.

## The host: three WARN lines, none about the validator's peers

1. `tcp.retrans_interval` WARN: 1 retransmission in only 30 segments (`metrics.tcp_retrans_segs_delta`,
   `tcp_out_segs_delta`). The host namespace carries only the operator's SSH session and the
   monitoring jobs, so this is too little traffic for a rate and the tool gives none.
2. `tcp.retrans_boot` WARN: 1.134576 % since boot (13320 of 1174007 segments). Same
   traffic: SSH and monitoring calls to distant servers over 15.30992 days. It is 0.262 % of the
   volume the container sent (derived by hand: host `tcp_out_segs_boot` / container `tcp_out_segs_boot`).
   Worth a second look only if SSH feels slow.
3. `nic.docker0.boot` WARN: 2 drops (`interfaces.docker0.drops_boot`, all `tx_dropped_boot` = 2) on the default
   Docker bridge, which is `down` and has carried 0 packets. Harmless: the validator uses its own
   bridge (`bridge#1`). An operator can add `docker0` to `ignore_interfaces`; the run keeps the default config.

Everything else on the host passes: physical interface `ens5` 895502044 packets since boot with 0 errors
and 0 drops; input-queue drops since boot 0 (`softnet_dropped_boot`); budget overruns 4 in the
interval, 3.999747 per minute (WARN above 60); conntrack 51 of 1048576 (0.004864 %); TCP memory
248 pages of 59363 (0.417769 %); `somaxconn` 4096, `tcp_max_syn_backlog` 256, SYN cookies 1.

`scope.tcp_coverage`: 44586 TCP segments (host + container) for 44690 packets on the physical
interface, 99.767286 % (`scope_tcp_share_pct`).

## What the first run got wrong, and the fix

The first run (2026-12-19T01:33:11Z, tool version 1.0, `transcript-run1.txt`) read only the host's
counters. It saw 49 sent segments in a minute while the interface carried 44393 packets, and
graded the retransmission check UNKNOWN: the tool was looking at the wrong namespace and did
not say so. Changes made before the second run (version 1.1):

- `--netns-pid` reads the container's counters and its three settings; they get their own checks.
- `scope.tcp_coverage` warns when the counters read do not cover the traffic. Graded with 1.1,
  the first run's snapshot gives exactly that warning: 93 segments for 44393 packets,
  0.209492 % (`example-host-only/result.json`, `metrics.scope_tcp_share_pct`).
- Thin-traffic rule: under 100 segments is PASS with no retransmission and WARN with one,
  instead of UNKNOWN.
- Drops on an interface that never carried a packet are WARN with the count, instead of UNKNOWN.

Run 1's own output is kept unchanged in `transcript-run1.txt`; its `result.json` (version 1.0) is
not published because 1.1 grades the same snapshot differently.

## Not checked

No load was generated, so nothing here says how the host behaves under a flood. The interval
was one quiet minute. Interfaces inside the container were not read (see README, Limits).
