# Maintenance-window runbook for a Post Fiat validator

For a planned outage of one validator: a host reboot for a kernel update, a container
restart, or a short host move. The planner only reads. The outage itself is the
operator's decision and is not done by any script here.

## 1. Pick the window

1. Measure how long the outage really takes on your host (last reboot: `uptime -s` minus
   the shutdown time in the journal) and plan with a rounded-up number. Default plan:
   300 s down + 120 s to sync and propose again.
2. Not within 24 h before the weekly Dynamic UNL scoring round (the planner reads the
   round list and predicts the next one from the usual spacing). The best slot is the day
   after a round: the missed validations then have a week to age out of the 24 h figure.
3. Not while another outage is still inside the 24 h agreement window (C07 shows this).
4. Between two flag ledgers (every 256th ledger, about 13 minutes apart). On a flag ledger
   validators cast amendment, fee and negative-UNL votes. C10 gives the number of seconds
   to wait so the whole outage fits between two of them.
5. When someone can watch the node come back. Do not schedule it unattended.

## 2. Pre-flight (within 15 minutes of the start)

    PF_MASTER_KEY=<master public key> python3 maint_window_plan.py collect /tmp/mwp \
        --rpc-cmd "sudo docker exec postfiatd curl -s localhost:5005 -d '{\"method\":\"server_info\"}'"
    python3 maint_window_plan.py audit /tmp/mwp --outage-seconds 300
    bash crosscheck.sh /tmp/mwp          # optional: recompute the numbers with jq + awk

| Result | Meaning | Action |
| --- | --- | --- |
| GO (exit 0) | every check passed | start within the snapshot limit (15 min) |
| WAIT (exit 1) | timing or margin is poor now | follow the hint (e.g. `--start-in N`), or collect again later |
| NO-GO (exit 2) | the node itself is unhealthy | fix the node first; do not add a planned outage on top |
| UNKNOWN (exit 3) | an input could not be read | find out why; never treat it as GO |

Also note by hand before starting: `docker inspect` StartedAt and RestartCount, the
validated ledger number, peers, and the 24 h / 30-day agreement figures.

## 3. Abort criteria (do not start, or stop before the point of no return)

- Overall result is not GO, or the snapshot is older than 15 minutes.
- Fewer than 3 spare proposers above quorum (C09), or the node is not proposing.
- Another UNL validator is visibly down or the network pace is unusual (C05).
- A scoring round is running or due within 24 h (C11).
- You cannot reach the host by a second path (console) if SSH does not come back.

## 4. Post-flight

1. Container running, `RestartCount` as expected, new `StartedAt`.
2. `server_state` goes connected -> syncing -> full -> proposing; note the seconds each took.
3. Validated ledger age under 10 s, peers back near the usual count.
4. Kernel/package state: the reboot flag is gone (`/var/run/reboot-required` absent).
5. 30-60 minutes later: 1 h agreement back to 1.0; compare the missed count with the
   planner's forecast and write both down. If real missed is more than twice the forecast,
   raise `--resync-seconds` for next time.
6. If the node is not proposing 10 minutes after it came back: treat it as an incident
   (logs, peers, clock), not as part of the window.

## 5. What the forecast does not know

- It assumes the node misses every ledger while away and none after the resync allowance.
- VHS agreement windows roll, so the "after" figures are the worst moment, right after
  the outage.
- `last_close.proposers` is read as "other trusted validators that proposed in the last
  round"; the margin is that number minus the quorum.
- The next scoring round is a prediction from past spacing, not a published schedule.
