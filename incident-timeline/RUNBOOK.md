# Runbook: building a timeline after an incident

Use after any reboot, crash, container restart or unexplained gap. Everything here is read-only.

1. **Do not restart anything to "see if it helps".** First check the node is healthy now
   (container running, node state, peers). If it is not, follow your recovery playbook first.
2. **Pick the window.** Start 15 minutes before the first sign, end 15 minutes after recovery.
   `journalctl --list-boots` shows boot start and end times if a reboot is suspected.
3. **Collect** (seconds, light on the host):
   `python3 incident_timeline.py collect --since "..." --until "..." --container postfiatd --docker-cmd "sudo docker" --out snap`
   Exit 2 means the journal could not be read: check group `adm`/`systemd-journal` or use sudo.
4. **Build:** `python3 incident_timeline.py build snap --json-out result.json --text-out timeline.txt`
5. **Read the classification.**

   | Classification | What it means | Next step |
   | --- | --- | --- |
   | `clean_reboot` | a shutdown was requested, then the host booted | confirm who or what asked (the `sudo` line, unattended upgrades, the cloud provider) |
   | `crash_reboot` | new boot with no shutdown lines | durations are upper bounds; check the provider's event log and `oom_kill_seen_before` |
   | `reboot_without_request_line` | stop lines but no request in the window | widen the window backwards and collect again |
   | `container_restart` | container stopped and started, host stayed up | read `operator_command_before` and `oom_kill_seen_before` |
   | `container_stopped` | container stopped and no start in the window | it may still be down: check now |
   | `no_incident` | nothing matched | wrong window, or the problem was inside the node: read the node log |
   | `UNKNOWN` | journal missing or empty | fix access or the window; do not report numbers |

6. **Check the labels.** `MEASURED` is from two log lines. `UPPER_BOUND` is a limit. `UNKNOWN`
   stays unknown in the postmortem. If `clock_steps` is not empty, quote the corrected value and say so.
7. **Check `container_now`.** `NO` means the container started again after the window: there is a
   second event to look at.
8. **Cross-check** before publishing numbers: `./crosscheck.sh result.json "since" "until" "sudo docker" postfiatd`
   must end with `all values MATCH`.
9. **Add what the journal cannot show:** when the node reached `proposing`/`full` again, missed
   validations from a validation history service, and peer count.
10. **Write the postmortem** (see `sample/POSTMORTEM.md`): summary, impact, timeline, what went
    well, what to change, open questions. Blameless: describe actions and systems, not people.
11. **Read the snapshot before sharing it** (addresses, key fingerprints and the hostname are
    replaced, `sudo` command lines are kept), and keep it with the postmortem.
