# Tabletop drill: the validator host runs out of memory

A 60 to 90 minute exercise on paper for a Post Fiat validator on a small host (for example
`postfiatd` in Docker on 4 GB of RAM). Nothing is restarted, stressed or reconfigured. The
only live part is `run_drill.sh`, which reads the host's current values so the team can see
how far each stage of the scenario is from today.

## Scenario

The validator process grows by a steady amount every day (measure yours with
`memory-trend/` in this repository). Free memory shrinks, the kernel starts to move pages
to swap, tasks begin to stall while they wait for memory, and finally the kernel's OOM
killer ends the largest process, which is the validator. Docker starts it again and the
node needs several minutes to catch up. Every minute the node is not validating costs
agreement score.

## Roles

| Role | Who | Decides |
|---|---|---|
| Operator | the person who owns the validator | every restart, resize or configuration change |
| On-call | whoever reads the alerts first (may be the operator, or an automation) | whether to wake the operator; runs read-only checks only |
| Scribe | anyone | fills in the drill record |

## How to run it

1. Read the scenario aloud (5 min).
2. Run `bash run_drill.sh postfiatd` on the host and keep the transcript (5 min). It is read-only.
3. Walk through the injects in order (40 to 60 min). For each one: read the signal, look at
   today's value in `result.txt`, answer the questions, write the decision in the record.
4. Write findings and the after-action list (15 min).

## Injects

Thresholds are the defaults of `oom_precheck.py audit`; change them with flags.

| # | Inject (what the facilitator announces) | Detection signal and check | Read-only command that shows it | Decision to make | Who decides |
|---|---|---|---|---|---|
| I1 | "Available memory has fallen under the warning line." | `MemAvailable` under 15% of `MemTotal` (C01 WARN), under 5% (FAIL). C07 shows how much of RAM the validator itself holds. | `grep -E '^(MemTotal\|MemAvailable):' /proc/meminfo` | Is the growth the validator or something else? Schedule a planned restart in a quiet window, add swap, or resize? Nothing is done during the drill. | Operator |
| I2 | "Swap is half full and still filling." | Swap used at or above 50% (C02 WARN), 90% (FAIL); no swap at all is also WARN. | `grep -E '^Swap(Total\|Free):' /proc/meminfo` and `swapon --show` | By what date is swap full at the measured growth rate? Is a restart booked before that date? | Operator |
| I3 | "The node is slow: tasks are stalling on memory." | PSI memory `some avg60` at or above 10 (C03 WARN) or `full avg60` at or above 5 (C04 WARN). | `cat /proc/pressure/memory` | Stalls delay validations now. Decision point: controlled restart now (a short known outage) or wait and risk an OOM kill (a longer unplanned one). Not executed in the drill. | Operator; on-call may wake the operator |
| I4 | "The kernel has killed the validator (OOM)." | `oom_kill` in `/proc/vmstat` is 1 or more since boot (C05 FAIL); container cgroup `memory.events` `oom_kill` is 1 or more, or Docker reports `OOMKilled=true` (C06 FAIL). | `grep oom_kill /proc/vmstat`; `docker inspect -f '{{.State.OOMKilled}} {{.RestartCount}} {{.State.StartedAt}}' postfiatd`; `journalctl -k -b \| grep -i 'out of memory'` | Did Docker bring the container back by itself (restart policy)? If it did not: decision point, start it by hand. Not executed in the drill. | On-call confirms the facts; operator decides any action |
| I5 | "The node is back and catching up." | Container younger than 60 minutes or `RestartCount` 1 or more (C08 WARN); `server_state` is `connected`, `syncing` or `tracking` (C09 WARN). | `docker inspect -f '{{.State.StartedAt}} {{.RestartCount}}' postfiatd`; `server_info` RPC | Wait and watch, do not restart again while it is syncing. When is it "recovered"? (state `full` or `proposing`, validated ledger age under 10 s, peers back.) What caused the kill, and what changes before the next one? | Operator |

Questions for every inject: Who would have noticed, and how (alert, dashboard, by chance)?
How long after the signal appeared? What is the first read-only command? What is the
decision, and is the person who decides reachable?

## Rules that keep the drill safe

- Read-only. No `docker restart`, no `docker stop`, no memory stress, no configuration edits.
- Every step that would restart or change the validator is written down as a **decision point** and stops there.
- No secrets in the record: no tokens, no seeds, validator keys only in shortened form.
- Take `docker inspect` `StartedAt` and `RestartCount` before and after and `diff` them; `run_drill.sh` does this.

## What the counters can and cannot tell you

- `/proc/vmstat` `oom_kill` counts every OOM kill on the host since boot. It survives a container restart, not a reboot.
- The container cgroup's `memory.events` belongs to the running container. It starts again from 0 when the container is created anew.
- A container without a memory limit (`memory.max` = `max`) is killed by the host-wide OOM killer, so look at the kernel counter and the kernel log too.
- A value that cannot be read is reported as UNKNOWN. Treat UNKNOWN as "go and look", never as healthy.

## Drill record (template)

```
Date (UTC):                 Facilitator:              Operator:
Host size:                  Measured growth per day:  Tool version:
Snapshot directory and SHA-256 of result.txt:
Before/after StartedAt and RestartCount identical (diff empty)?  yes / no

Inject | Live value today | Threshold | FIRED today? | Who would notice, and how | Decision | Owner
I1     |                  |           |              |                           |          |
I2     |                  |           |              |                           |          |
I3     |                  |           |              |                           |          |
I4     |                  |           |              |                           |          |
I5     |                  |           |              |                           |          |

Findings:
After-action items (recommendation, owner, due date):
```
