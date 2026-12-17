# Runbook: validator host drift

One page. Works with `host_drift.py compare`. Nothing here restarts the validator.

## Routine

1. Take a baseline right after a change you made on purpose and have checked (new script,
   timer, image, kernel). Note its SHA-256 somewhere off the host.
2. Compare daily, and always before and after maintenance:
   `python3 host_drift.py snapshot --out now-$(date -u +%Y%m%dT%H%MZ) --docker-cmd "sudo -n docker"`
   then `python3 host_drift.py compare baseline now-... --out result-...`.
3. Read the exit code: 0 nothing to do, 1 go to the table, 2 fix what could not be checked.

## What to do for each result

| Result | Typical item | First question | Action |
| --- | --- | --- | --- |
| CHANGED `sha256` | unit file, script, compose file, sshd or apt setting | Did I edit this? | If yes: re-baseline. If no: read the file, compare with your backup or repository copy, find who and when (`stat`, shell history, `journalctl`), restore the known copy. A changed unit file is not active until `daemon-reload`, so check `systemctl show <unit> -p NeedDaemonReload`. |
| CHANGED `mode` / `uid` / `gid` | script, secret file | Is a secret now readable by others? | Put the mode and owner back first (for a secret: at once), then find the cause. If a key or token file was world-readable for any time, plan to rotate it. |
| CHANGED `size` / `mtime_ns` (secret) | `.env`, node config, alert settings | Was the config or a token edited? | Content is not shown by design. Check your change log; compare with your offline copy. An edited node config takes effect at the next restart, so settle this before any restart. |
| CHANGED fact `container.image_id` / `config_image` | new image | Was an update planned? | If not, find what pulled it (update timer, manual `compose up`). Check the node version and state (`server_info`) and agreement for the hours after the change. |
| CHANGED fact `container.started_at` / `restart_count` | the container restarted | Planned? | If not: read `docker inspect` exit code and OOM flag, `journalctl -k` for OOM kills, the auto-heal and memory-guard logs. Count missed validations from the agreement record. |
| CHANGED fact `port_bindings`, `mounts`, `privileged`, `cap_add`, `network_mode`, `env_names` | runtime settings | Is an admin port now public, or a new mount present? | Treat an admin port bound to all addresses as urgent: close it at the firewall first, then fix the compose file in a planned window. |
| CHANGED fact `kernel.release` / `docker.server_version` | host was rebooted or Docker updated | Planned? | Check that unattended upgrades are not allowed to restart Docker. Re-baseline after confirming the validator is back to proposing. |
| ADDED | new unit, timer, script, `daemon.json`, secret file | Do I know this file? | Unknown unit or script: read it before anything else, check its timer and what it runs as. If it is yours: re-baseline. |
| REMOVED | unit, timer, `*.wants` link, script | Was a check or alert switched off? | A missing `timers.target.wants` link means the timer is disabled: a monitoring job has stopped running. Restore it from your copy and enable it; no validator restart is needed. |
| UNKNOWN | unreadable file, unlistable directory, docker command failed | Why could it not be read? | Not a pass. Run the snapshot with enough rights (sudo for root-only directories), or fix the `--docker-cmd`. `absent-in-both` means the config names a file this host does not have: remove it from the config and re-baseline. |

## When to re-baseline

- After every planned and verified change (and only then). Keep the old baseline folder; the
  tool never overwrites one.
- After changing the tool's config (compare refuses two snapshots with different configs).
- Never re-baseline to make an unexplained CHANGED, ADDED or REMOVED go away.

## Escalate

Stop and treat it as a security incident when: a secret's mode or owner changed and you did
not do it, an unknown unit or script appeared, or an admin port binding changed. Do not
restart the validator to "clean up" before you have a copy of the snapshot and result.
