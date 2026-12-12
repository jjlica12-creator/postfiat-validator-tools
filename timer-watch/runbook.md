# Runbook: silent monitoring failure (paper only)

**Use when:** the daily message did not arrive, an outage was found by a person instead of an alert, or
`timer_watch_audit.py` exits 1. Assume the validator's health is *unknown*, not fine. Steps 1-4 are read-only.

**1. Check the validator first (1 min).** Do not trust the silent jobs; ask the node directly.
`docker exec <container> curl -s localhost:5005 -d '{"method":"server_info"}' | jq '.result.info|{server_state,peers,age:.validated_ledger.age}'`
Good: `proposing`, 10 or more peers, age 10 s or less. If not, switch to the validator incident runbook and come back later.

**2. Audit the jobs (1 min).** `python3 timer_watch_audit.py audit --prefix <prefix> --days 15 > raw.json; echo $?`
then `jq -r '.timers[]|[.timer,.verdict,.ok_streak,.reasons[0]]|@tsv' raw.json`. Exit 2 means the audit itself could not run.

**3. Read the verdict.**

| Verdict | Meaning | Look at (read-only) | Likely cause |
| --- | --- | --- | --- |
| STALE | was running, stopped | `systemctl status X.timer`, `journalctl -u X.service -n 50` | hung run blocking the next one, timer stopped, host was off |
| FAILING, `ok_streak` 0 | broken now | exit code in `.failures`, then the job's own output | changed API or format, expired token, missing tool |
| FAILING, `ok_streak` > 0 | broken earlier, recovered | rerun with a shorter `--days` | confirm the fix, note how long it was blind |
| DISABLED | will never fire | `systemctl is-enabled X.timer` | intentional? record it with `--expect-disabled` |
| NEVER_RUN | active, no trace of a run | `systemctl cat X.timer` | wrong schedule or wrong `Unit=` |
| INSUFFICIENT_DATA | cannot judge gaps | `journalctl --list-boots` | monthly job, short journal: use a longer `--days` |
| all OK, still no messages | jobs run, alerts are lost | is there a recent message in the alert chat? | alert token, chat or network; send errors may be ignored |

**4. Measure the blind time.** From `longest_gap_from`/`longest_gap_to`, or the first and last entry of `.failures`. Then check for
missed events in that period: agreement history (public VHS) and the container's `StartedAt`.

**5. Fix (needs the operator's OK; not done in this exercise).** Back up the script, test it with sending turned off,
change one thing, run that one job once, confirm a message arrives. Restarting the validator is never part of this fix.

**6. Close.** Audit again after two scheduled intervals: verdict OK and `ok_streak` of 2 or more. Write down cause, blind time, and what would have caught it sooner.

**Prevention:** run the audit weekly from a *different* machine over ssh; expect one daily message and treat its absence as an alert;
give each job an `OnFailure=` notifier; make a check alert on "could not check", not only on "checked and bad".

**Worked example (Dec 2026, testnet):** a daily release-watch job failed 11 runs in a row (Nov 28 16:00 - Dec 8 16:00 UTC) because its
text match did not fit the API's JSON. No alert was sent: no `OnFailure=`, and the script stopped before its send step. It was fixed on
Dec 8 (4 successes since). The audit reports FAILING over 15 days and OK over 3 days.
