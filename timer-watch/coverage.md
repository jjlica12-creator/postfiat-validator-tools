# Failure-mode coverage table

Which job would notice which failure, and how fast. Read from the job scripts and, for rows marked [sim], confirmed
with `offline_blindspot_test.sh` (stubbed commands, never the live node). "Audit" = `timer_watch_audit.py`, run by hand or from another machine.

| Failure mode | healthcheck (5 min) | autoheal (2 min) | daily-summary (24 h, runs the full health report) | Other | Covered? / gap |
| --- | --- | --- | --- | --- | --- |
| Process/container down | alert on 2nd failed run, ~5-10 min [sim] | restart + alert after 3 checks, ~6 min | state shown as `?` | - | **Yes**, two independent jobs |
| RPC dead, container still up | **no alert**: job exits 7 before its alert code [sim] | counts as `unreachable`, restart + alert after ~6 min | state shown as `?` | - | **One job only.** If autoheal is off or dead, nothing alerts before the daily message |
| Not proposing | alert on 2nd failed run [sim] | restart + alert after ~6 min | FAIL line | round-report shows the score later | **Yes**, two independent jobs |
| Stale validated ledger, state still `proposing` | **not checked** [sim: age 900 s, no alert] | not checked | WARN >10 s, FAIL >30 s | - | **Gap:** up to 24 h |
| Low peers (1-9) | **only 0 peers alerts** [sim: 3 peers, no alert] | not checked | WARN <10, FAIL <5 | - | **Gap:** up to 24 h |
| Disk full | alert at >=85% used [sim] | not checked | WARN <20% free, FAIL <10% | disk-trend: +5 points in a day | **Yes** |
| Expired / expiring validator list | not checked | not checked | status + days left, WARN/FAIL line | - | **Daily only** (enough: expiry is known days ahead) |
| Off the Dynamic UNL | not checked | not checked | WARN line | round-report | **Daily only** |
| Job runs but fails every time | - | - | - | no service has `OnFailure=` | **Gap:** silent. Happened: release-watch failed 11 of 11 runs, Nov 28 - Dec 8. Audit: FAILING |
| Job stops being scheduled (timer dead or disabled) | - | - | a missing daily message is the only hint | `list-timers --all` did not list the 2 disabled timers | **Gap:** silent. Audit: STALE / DISABLED |
| Alert delivery broken (bad token, Telegram down) | send error ignored (`\|\| true`): job still "succeeds" | same | send error fails the job | disk-trend, release-watch, reboot-watch also fail | **Gap:** for healthcheck and autoheal the audit cannot see it; the missing daily message is the signal |
| Whole host down or offline | - | - | - | every job lives on this host | **Gap:** needs a check from another machine |

Biggest gaps, in order: (1) nothing outside the host notices that the host is gone; (2) failed jobs notify nobody;
(3) the healthcheck stays silent on a dead RPC; (4) ledger age and low peers are only looked at once a day.
Nothing was changed on the host as part of this audit.
