# netstack-audit

Read-only health audit of the Linux network stack on a validator host. It reads kernel counters
that are already there, twice, a short time apart, and grades what changed in between: TCP
retransmissions, dropped connection attempts, queue drops, socket memory pressure, interface
errors and drops, per-CPU input queue drops, connection-tracking table use and three settings.

A validator that falls behind or loses peers is often blamed on the validator software when
the cause is one level down: a lossy link, a full accept queue, a full conntrack table. These
counters show that, and nothing has to be installed or sent to read them.

## What it touches

`collect` opens files under `/proc` and `/sys` for reading and sleeps between two reads. It
sends no packet, starts no other program and changes no setting. `build` works on the saved
file only. Python 3 standard library; no install.

| Read | For |
| --- | --- |
| `/proc/net/snmp`, `/proc/net/netstat` | TCP, UDP and IP counters |
| `/proc/net/sockstat` | sockets in use, orphans, TCP memory pages |
| `/proc/net/softnet_stat` | per-CPU input queue drops and budget overruns |
| `/sys/class/net/*/statistics/*`, `operstate` | packets, errors and drops per interface |
| `/proc/sys/net/netfilter/nf_conntrack_count`, `_max` | connection-tracking table use |
| `/proc/sys/net/...` (8 settings) | `somaxconn`, `tcp_max_syn_backlog`, `tcp_syncookies`, `tcp_mem`, `tcp_max_orphans`; three more are reported, not graded |
| `/proc/uptime` | since-boot rates, and to notice a reboot between the two reads |
| with `--netns-pid PID`: `/proc/PID/net/{snmp,netstat,sockstat}` and `/proc/PID/root/proc/sys/net/...` | the same TCP/UDP/IP counters and three settings of a container's own network namespace |

## Use

```
# 1. collect: two samples, 60 s apart, in one snapshot file
python3 netstack_audit.py collect --interval 60 --out snapshot.json

# validator in a Docker container with its own network (the usual bridge setup):
PID=$(sudo docker inspect -f '{{.State.Pid}}' postfiatd)
sudo python3 netstack_audit.py collect --interval 60 --netns-pid "$PID" --out snapshot.json

# 2. build: grade the snapshot offline, write result.json, print the report
python3 netstack_audit.py build --snapshot snapshot.json --config thresholds.json --out result.json
```

`--out` is always a file. `sudo` is needed only for the container's three settings
(`/proc/PID/root/...`); without it they are graded UNKNOWN and everything else still works.
Exit code of `build`: 0 PASS, 1 WARN, 2 FAIL, 3 UNKNOWN. The worst check decides; FAIL outranks
UNKNOWN. Missing or unreadable data is UNKNOWN, never PASS.

**Why `--netns-pid` matters.** A container on a Docker bridge has its own network namespace, and
the kernel keeps TCP counters per namespace. The host's `/proc/net/snmp` then shows only the
host's own connections (SSH, monitoring), not the validator's peers. The tool notices this by
itself: check `scope.tcp_coverage` compares the TCP segments it saw with the packets on the
physical interfaces and warns when they do not add up. `sample/example-host-only/` is a real
run where this happened (93 segments against 44393 packets).

A snapshot can be graded again anywhere and gives the same bytes:

```
python3 netstack_audit.py build --snapshot sample/run/snapshot.json --config thresholds.json --out /tmp/r.json
cmp /tmp/r.json sample/run/result.json      # same bytes (checked on Python 3.12 and 3.13)
bash crosscheck.sh sample/run/snapshot.json sample/run/result.json
```

## Checks

Rates use the time between the two samples (monotonic clock). "Interval" checks look only at
what happened between the samples; "boot" checks use the totals since boot. Limits are in
`thresholds.json`; a value equal to a limit does not trip it.

| Check | Value | WARN above | FAIL above |
| --- | --- | --- | --- |
| `sample.interval` | seconds between samples | 20 % off the requested interval | UNKNOWN if uptime went backwards (reboot) |
| `tcp.retrans_interval` | RetransSegs / OutSegs, % | 1 | 5 |
| `tcp.retrans_boot` | same, since boot | 1 | 5 |
| `tcp.listen_interval` | ListenDrops per minute | 0 | 10 |
| `tcp.listen_boot` | ListenDrops per day since boot | 10 | 1000 |
| `tcp.queue_drops_interval` | TCPBacklogDrop + TCPRcvQDrop + RcvPruned + TCPReqQFullDrop per minute | 0 | 10 |
| `tcp.in_errors_interval` | InErrs + InCsumErrors per minute | 0 | 10 |
| `tcp.memory_events_interval` | TCPMemoryPressures, TCPAbortOnMemory | any pressure event | any abort |
| `tcp.mem_usage` | sockstat TCP `mem` / `tcp_mem` pressure value, % | 70 | 100 |
| `tcp.orphans` | orphaned sockets / `tcp_max_orphans`, % | 50 | 90 |
| `udp.errors_interval` | InErrors + RcvbufErrors + SndbufErrors + InCsumErrors per minute | 0 | 60 |
| `ip.discards_interval` | InDiscards + OutDiscards + InHdrErrors + OutNoRoutes per minute | 0 | 60 |
| `softnet.dropped_interval` | input-queue drops per minute, all CPUs | 0 | 10 |
| `softnet.time_squeeze_interval` | budget overruns per minute, all CPUs | 60 | 600 |
| `conntrack.usage` | tracked connections / maximum, % (higher sample) | 70 | 90 |
| `sysctl.somaxconn` | setting | below 1024 | below 128 |
| `sysctl.tcp_max_syn_backlog` | setting | below 128 | below 64 |
| `sysctl.tcp_syncookies` | setting | 0 (off) | |
| `nic.<name>.state` | `operstate` of a physical interface | | not `up` |
| `nic.<name>.interval` | errors % and drops % of packets | errors 0, drops 0.01 | errors 0.1, drops 1 |
| `nic.<name>.boot` | same, since boot | errors 0.001, drops 0.01 | errors 0.1, drops 1 |
| `scope.tcp_coverage` | TCP segments seen / packets on physical interfaces, % | below 5 (with at least 1000 packets) | |
| `<label>.tcp.*`, `<label>.udp.*`, `<label>.ip.*`, `<label>.sysctl.*` | the twelve counter and setting checks again, for the namespace given with `--netns-pid` | as above | as above |

Rules for thin data, so that a quiet host is not graded on noise:

- Fewer than 100 segments sent in the interval: PASS if none was retransmitted, WARN (no rate
  given) if some were.
- Fewer than 100 packets on an interface: PASS if no error or drop, WARN if there was one.
- Errors or drops on an interface that never carried a packet: WARN.
- A counter that is lower in the second sample (reset, container restart): UNKNOWN.
- A counter this kernel does not have is left out of its sum and listed in
  `<prefix>_missing_counters`; if none of a group is readable the check is UNKNOWN.
- Conntrack files missing: UNKNOWN, unless `conntrack_required` is `false` (host without
  connection tracking), then the check is left out and `conntrack_checked` is `false`.

Interfaces in `ignore_interfaces` (default `lo`) are listed but not graded. Docker bridge and
veth names are random ids; the tool writes them as `bridge#1`, `veth#1`.

## result.json

Top level: `overall`, `exit_code`, `counts`, `checks_total`, `not_pass` (ids), `checks`,
`metrics` (host), `namespaces.<label>.metrics`, `interfaces.<name>`, `thresholds` (the config
used), `snapshot_sha256`, sample times. Each entry of `checks` has exactly these keys:
`id`, `grade`, `value`, `unit`, `warn`, `fail`, `detail`. Every number in the report and in
`sample/FINDINGS.md` is a named field (deltas end in `_delta`, since-boot totals in `_boot`).

## Tests

```
python3 selftest.py     # 282 assertions on made-up counter files, no network, no real /proc
python3 mutants.py      # 52 one-line faults put into a copy of the tool; each must fail the self-test
bash crosscheck.sh SNAPSHOT RESULT   # awk redoes every rate from the raw text; jq only unpacks
```

`selftest_output.txt` and `mutants_output.txt` are the full outputs. The two transcripts under
`sample/` were made one commit earlier, when the self-test had 279 assertions and two mutants
(M46, M50) were caught by a crash in the test instead of an assertion; three assertions were
added and M46 was rewritten so that all 52 now fail on an assertion. `netstack_audit.py`,
`thresholds.json` and `crosscheck.sh` are unchanged since the transcripts. `run_live.sh` is the
script behind `sample/transcript-run2.txt`: hashes, container state before, tests, collect,
build, rebuild + `cmp`, cross-check, a tamper control (three numbers changed in a copy must give
three MISMATCH), a scan of the outputs for addresses, keys and host names, container state after.

## Files

| File | What |
| --- | --- |
| `netstack_audit.py` | the tool (`collect`, `build`) |
| `thresholds.json` | limits |
| `selftest.py`, `mutants.py`, `crosscheck.sh`, `run_live.sh` | tests and the live-run script |
| `RUNBOOK.md` | what to do for each WARN / FAIL |
| `sample/run/` | real run on a validator host (host + container namespace): snapshot, result, container state before / after |
| `sample/FINDINGS.md` | what that run showed |
| `sample/example-host-only/` | real first run without `--netns-pid`, graded with the current tool: `scope.tcp_coverage` WARN |
| `sample/example-unhealthy/` | made-up counters showing FAIL, WARN and UNKNOWN lines |
| `sample/transcript-run1.txt`, `transcript-run2.txt` | command output of both runs (run 1 used version 1.0, before the namespace option) |
| `SHA256SUMS` | hashes of every file here |

## Limits

- Two samples a minute apart show the present and the since-boot average, not a burst an hour
  ago. Run it from a timer and keep the results if you need history.
- Since-boot numbers of a container namespace start at the container's start, not the host's
  boot; the per-day rate still divides by host uptime, so it can only be too low by the share
  of time the container was not running.
- TCP memory and orphan counts are kept for the whole kernel, so they are graded once (host).
- Interfaces inside the container's namespace are not read; the host end of the veth pair
  (`veth#N`) carries the same packets.
- `scope.tcp_coverage` is a rough plausibility check (segments against packets); it is there to
  catch "wrong namespace", not to measure anything.
- Thresholds are starting points for a validator with a few dozen peers, not kernel facts.
