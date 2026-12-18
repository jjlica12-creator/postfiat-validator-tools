# incident-timeline

Read-only incident timeline builder for a validator host. After a reboot, crash or container
restart it answers: what happened, in what order, and how long was the validator not running.

- `collect` reads the systemd journal for a UTC window (`journalctl -o json`) and the container's
  current state (`docker inspect`), and saves a small redacted snapshot folder. It changes nothing
  on the host; the only writes are the snapshot files.
- `build` works offline on a snapshot folder. It prints one ordered timeline, the gaps between
  events, and the "host down" and "container not running" durations. Anything the snapshot cannot
  prove is reported as `UNKNOWN`, and a value that is only a limit is labelled `UPPER_BOUND`.

Python 3 standard library only. Tested on Python 3.12 and 3.13.

## Use

```sh
python3 incident_timeline.py collect --since "2026-01-31 18:00:00" --until "2026-01-31 18:30:00" \
    --container postfiatd --docker-cmd "sudo docker" --out snap
python3 incident_timeline.py build snap --json-out result.json --text-out timeline.txt
```

`--out` of `collect` is a folder. `build` takes that folder; `--json-out` and `--text-out` are files.
`build` exits 0, or 3 when the classification is `UNKNOWN`. `collect` exits 2 when the journal
could not be read. The user running `collect` must be able to read the system journal (group
`adm` or `systemd-journal`, or root).

To rebuild the published sample and compare it with the published result:

```sh
python3 incident_timeline.py build sample/snapshot --json-out /tmp/result.json
sha256sum /tmp/result.json sample/result.json     # the two hashes are equal
```

## What it reports

| Field | Meaning | From |
| --- | --- | --- |
| classification | `clean_reboot`, `crash_reboot`, `reboot_without_request_line`, `container_restart`, `container_stopped`, `no_incident`, `UNKNOWN` | boot changes and event lines |
| host_down | old boot's `Journal stopped` line to the new boot's kernel `Linux version` line | wall clock |
| container_not_running | container scope `Deactivated` line to its `Started` line | wall clock across boots, monotonic clock inside one boot |
| shutdown_duration, request_to_container_stop | from the first shutdown request line | wall clock |
| boot_to_network_online, boot_to_container_start, container_start_to_first_monitor_check | boot sequence gaps | monotonic clock |
| clock_steps | jumps of the wall clock against the monotonic clock (0.1 s or more) | every journal entry in the window |
| container_now | does docker's `StartedAt` equal the last start in the window (within 5 s)? | `docker inspect` |

Rules for honest numbers:

- No `Journal stopped` line (a crash): the last journal entry of the old boot is used and the value
  is labelled `UPPER_BOUND`, because the host may have died any time after that line.
- No container start line after the reboot: `container_not_running` is `UNKNOWN`, never 0.
- A clock step in the new boot: lines written before the step carry the uncorrected clock. The raw
  value is kept and a `clock_corrected_s` value is added (raw plus the step). This assumes the old
  boot's clock was in sync and the clock after the step is right.
- The first monitoring check counts only if it comes after the container start. Monitoring lines are
  found by log identifier with `--monitor-regex` (default `(healthcheck|autoheal|monitor|watchdog)`).

## What is kept in a snapshot

Only journal lines that match an event rule (listed at the top of the script) are stored, with
time, monotonic time, boot id, identifier and message. Per boot: entry count, first and last entry
time, clock steps. Before storing, IPv4/IPv6/MAC addresses, SSH key fingerprints, base58 keys and
the hostname are replaced with placeholders, and container ids are cut to 12 characters. Read a
snapshot before sharing it: `sudo` command lines that match a rule are kept as written.

## Files

| File | What it is |
| --- | --- |
| `incident_timeline.py` | the tool |
| `selftest.py` | 128 checks on generated fixtures: clean reboot, crash, container restart without reboot, missing journal, clock step forward and back, container that never returned, two reboots, no monitoring line, docker not available, OOM kill, redaction, `collect` end to end with stub commands |
| `mutants.py` | 24 one-line mutants of the tool; the self-test must fail on each |
| `crosscheck.sh` | recomputes the key timestamps and durations with journalctl, jq, grep and awk and compares them with a `result.json` |
| `run_live.sh` | one read-only run with echoed commands, before/after container state and hashes |
| `RUNBOOK.md` | how to use the tool after an incident |
| `sample/` | a real run: a planned host reboot of a testnet validator on 2026-12-03 (snapshot, result, timeline, transcript, cross-check, postmortem) |
| `selftest_output.txt`, `mutants_output.txt` | output of the two test scripts |
| `SHA256SUMS` | SHA-256 of every other file in this folder (`sha256sum -c SHA256SUMS`) |

## Limits

- The journal shows when the container process started, not when the node was validating again.
  Pair it with the node's own state (`server_info`) or a validation history service for that.
- Events are found by message text from systemd, docker, chrony and the kernel as logged on
  Ubuntu 24.04 with Docker's systemd cgroup driver. Other setups may need new rules.
- A crash with a clock step leaves two uncertainties (upper bound and correction); both are shown.
