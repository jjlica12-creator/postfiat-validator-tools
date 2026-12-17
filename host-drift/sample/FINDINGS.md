# Findings: sample run on a testnet validator host (2026-12-17 UTC)

Files here: `transcript-baseline.txt` and `transcript-later.txt` (output of
`run_live.sh baseline` and `run_live.sh later`, unedited; each command is printed before its
output) and `result.txt` (the compare output). The tool ran as a normal user; `sudo` was used
only for `docker inspect` and `docker version`. Nothing was restarted or reconfigured.

- Baseline snapshot 20:35:14 UTC, later snapshot 20:44:39 UTC (9 min 25 s apart).
- Compare, 93 items: UNCHANGED 92, CHANGED 0, ADDED 0, REMOVED 0, UNKNOWN 1. Verdict
  INCOMPLETE, exit code 2.
- The 1 UNKNOWN: the directory with the alert settings can be listed by root and one group
  only, so a normal user cannot list it. The tool reports the group as UNKNOWN in both
  snapshots, not as unchanged. A run with sudo would cover it.
- Items covered: 14 unit files, 13 timer files, 12 enabled-links (11 timers, 1 service),
  17 operator scripts, the compose file, 2 sshd drop-ins, 2 apt auto-upgrade files, 3 secret
  files by metadata only, 19 facts (17 container settings, Docker server version, kernel
  release) and 10 glob groups.
- Independent cross-check (`crosscheck.sh`, no Python) of each snapshot: 80 checks,
  0 mismatches: 49 file hashes with `sha256sum`, 12 link targets with `readlink`, 3 secret
  files with `stat` only, 7 facts with `uname` and `docker inspect`, 9 group counts.
- Tamper control: with one file hash and the kernel value altered in a copy of the baseline
  snapshot, the cross-check printed exactly those 2 MISMATCH lines and exited 1.
- No restart: container start time, restart count and image id are the same at the start
  and end of both runs.
- Two of the 13 timers have no enabled-link; they were disabled on purpose earlier. A
  baseline records that state, so a later re-enable or a further disable shows as drift.

What to do with each kind of result: [RUNBOOK.md](../RUNBOOK.md).
