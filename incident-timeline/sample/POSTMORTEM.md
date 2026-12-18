# Postmortem: planned host reboot of a testnet validator, 2026-12-03

Blameless review, written from `timeline.txt` / `result.json` in this folder (built by
`incident_timeline.py` from the host's journal, window 18:00–18:30 UTC, 2,605 journal entries
read, 32 events kept). Every number below is in `result.json` and was recomputed independently
in `crosscheck.txt` (all values MATCH). The review was done on 2026-12-18 from logs only; nothing
on the host was restarted or changed for it.

## Summary

The operator rebooted the validator host on purpose (`systemctl reboot` at 18:14:16.125 UTC).
The shutdown was clean, the host was down for about 4.8 seconds, and the validator container
was not running for about 19.3 seconds. The container came back by itself through its restart
policy. The first monitoring check after the start reported `ok: proposing`.

## Impact

| Measure | Value | Label |
| --- | --- | --- |
| Host down (journal stopped → kernel boot) | 3.749 s by the logged clock, **4.808 s** clock-corrected | MEASURED |
| Container not running (scope deactivated → scope started) | 18.212 s by the logged clock, **19.271 s** clock-corrected | MEASURED |
| Validator not proposing | at least 19.3 s, at most 71.4 s | bounds, see below |
| Missed validations | not measured here | UNKNOWN |

The journal shows when the container process started, not when the node was in consensus again.
The lower bound is the container gap. The upper bound is the first monitoring line that says
`ok: proposing`, at 18:15:28.932, which is 71.379 s after the container stopped (both times are
on a correct clock: one before the reboot, one after the clock step).

## Timeline (UTC)

| Time | T+ (s) | Event |
| --- | --- | --- |
| 18:14:16.125 | 0.000 | operator runs `systemctl reboot` (sudo line) |
| 18:14:16.130 | 0.005 | systemd-logind: "The system will reboot now!" |
| 18:14:16.448 | 0.323 | systemd starts stopping docker.service |
| 18:14:17.552 | 1.428 | validator container scope deactivated (container stopped) |
| 18:14:17.835 | 1.710 | docker.service stopped |
| 18:14:24.263 | 8.138 | journal stopped (end of the old boot) |
| 18:14:28.011 | 11.886 | kernel of the new boot logs "Linux version" (logged clock, 1.06 s behind) |
| 18:14:32.474 | 16.349 | network-online target reached (4.463 s after kernel boot) |
| 18:14:34.186 | 18.061 | docker.service starting |
| 18:14:35.764 | 19.639 | validator container scope started (7.753 s after kernel boot) |
| 18:14:36.135 | 20.010 | docker.service started |
| 18:14:37.171 | 21.046 | systemd: startup finished (1.039 s kernel + 9.892 s userspace) |
| 18:14:41.270 | 25.146 | chrony selects a source and steps the clock by +1.059593 s |
| 18:15:28.932 | 72.807 | first monitoring line after the start: `ok: proposing` |

## What went well

- The stop was graceful: the container scope deactivated 1.1 s after docker began stopping, with
  no kill or timeout lines, and the whole shutdown took 8.138 s.
- The container returned without any action, 7.753 s after the kernel started.
- Docker's own record agrees with the journal: `StartedAt` 18:14:35.70 and `RestartCount` 0, read
  on 2026-12-18, so the container has not been started again since this reboot.

## What we learned

1. **The clock was 1.06 s off when the node started.** The container started 5.5 s before chrony
   stepped the clock, so the node ran its first seconds on a clock that was 1.06 s behind. On this
   occasion the check 52 s later was fine. Option to consider: start the container only after time
   sync (for example, docker.service ordered after `time-sync.target` with chrony's wait service).
   This is a configuration change and has not been made.
2. **Monitoring confirmed recovery within about a minute.** The first monitoring line came
   52.108 s after the container start; the host's raw journal shows that check was started by hand
   (a `sudo systemctl start` line that the snapshot does not keep). The next line, 12 s later
   (18:15:41.002, 65.2 s after the container start), has no such command before it. So after an
   unattended reboot the first automatic "ok" would arrive about 65 s after the start. No change
   needed; worth knowing when deciding how long to wait before worrying.
3. **Log timestamps around a boot need care.** The raw log clock understates this outage by 1.06 s
   (3.749 s against 4.808 s). Timelines that cross a boot should state which value they quote.

## Open questions

- How many validations were missed in this window? Needs a validation history source, not the journal.
- Exact time the node returned to `proposing` (between 18:14:35.8 and 18:15:28.9).

## Evidence in this folder

`snapshot/` (redacted input), `result.json`, `timeline.txt`, `transcript.txt` (the read-only run
with before/after container state and hashes), `crosscheck.txt` (journalctl + jq + grep + awk).
