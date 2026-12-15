# Patch / reboot window runbook for a validator host (paper only)

Scope: a single validator in Docker on Ubuntu, restart policy `always` or `unless-stopped`.
Nothing in this file was executed on a live validator. Adapt names (`postfiatd`, RPC port
5005) to your host.

## 1. Decide whether a window is needed
Run `patch_audit.py run`. Plan a window when any of these is true:
- C01/C02: a reboot is pending or a newer kernel is installed (a reboot is the only fix).
- C08/C09 FAIL: a Docker/containerd upgrade is due at the next unattended run. Either
  hold the package now (operator decision) or take the restart at a time you choose.
- C03 lists security updates that unattended-upgrades does not install by itself.

A WARN on C08 alone needs a configuration decision (blacklist the Docker packages, or
enable live-restore), not a window.

## 2. Estimate the cost before you start
A validator signs one validation per ledger. From the public Validator History Service,
the testnet closed about 27,360 ledgers per day in December 2026, one every ~3.2 s.

| Downtime (stopped until `proposing` again) | Missed validations (approx.) | That day's agreement |
| --- | --- | --- |
| 1 min (container restart) | 19 | 99.93% |
| 3 min | 57 | 99.79% |
| 5 min (typical cloud reboot plus resync) | 95 | 99.65% |
| 15 min | 285 | 98.96% |

These are arithmetic estimates (downtime / 3.16 s), not measurements of a reboot.
A 99.9% target over 30 days allows about 820 missed validations in total. Check how much
of that is already used before choosing the day. Do not patch in the hours before a
Dynamic UNL scoring round if a low day could cost the seat.

## 3. Pre-checks (all read-only)
1. Network is healthy without you: quorum margin is comfortable and no other validator
   is known to be down (public `server_info`, VHS).
2. Your node: `server_state` is `proposing`, validated ledger age under 10 s, peers above
   your normal minimum, `amendment_blocked` false.
3. Disk has room for the upgrade (several GB free on `/` and `/boot`).
4. Container restart policy is `always` or `unless-stopped` (C11), Docker is enabled at
   boot (`systemctl is-enabled docker`).
5. You have console access that does not depend on SSH (cloud serial console or
   snapshot), and a recent backup of the validator configuration and keys stored offline.
6. Note the current values for comparison afterwards: kernel, Docker version, container
   image digest, container start time, peer count, last full-day agreement.
7. Simulate first: `apt-get -s upgrade` (or `-s dist-upgrade`) prints what would change
   without changing anything. Stop if it wants to remove packages you need.

## 4. The window (operator-run, one step at a time)
1. Announce the window to anyone who watches your alerts; silence only your own alerts.
2. Install the updates (`apt-get upgrade`, or the specific packages). If Docker is
   upgraded the container stops here; with `unless-stopped` it starts again by itself.
3. If a reboot is needed: reboot once, after all packages are installed, so there is one
   outage rather than two.
4. Do not change the validator configuration or image in the same window. One change at
   a time keeps the cause of any problem obvious.

## 5. Confirm recovery
1. `docker ps`: the container is `Up`, start time is new, restart count is 0 or 1.
2. `server_info`: state moves `connected` -> `syncing` -> `full` -> `proposing`. Waiting
   several minutes for `proposing` is normal; `validated_ledger.age` under 10 s.
3. `pubkey_validator` is the expected key, peers are back near the earlier count.
4. `uname -r` shows the new kernel; `/var/run/reboot-required` is gone;
   `patch_audit.py run` shows C01 and C02 PASS.
5. Next day: VHS agreement for the day matches the estimate from section 2. A much larger
   gap means the node was slow to resync; look at the log for that period.

## 6. If it does not come back
- Container not running: `docker ps -a`, `docker logs --tail 100 postfiatd`. Start it
  with the same Compose file. Do not recreate it with different settings.
- Host does not boot: use the provider console, boot the previous kernel from the GRUB
  menu, then investigate.
- Node stuck in `connected`/`syncing` for more than 30 minutes: check peers, the clock
  (`timedatectl`), and disk space before anything else.
- Never copy the validator keys to a second running host to "cover" the outage: two
  nodes signing with the same key is worse than a short absence.
