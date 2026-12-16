# maint-window-plan

Read-only pre-flight planner for a planned validator outage (host reboot, container
restart). It answers: "if this validator is away for N seconds, is now a good moment?"
It never restarts or changes anything.

    PF_MASTER_KEY=<master public key> python3 maint_window_plan.py collect DIR \
        --rpc-cmd "sudo docker exec postfiatd curl -s localhost:5005 -d '{\"method\":\"server_info\"}'"
    python3 maint_window_plan.py audit DIR --outage-seconds 300 [--start-in 451]
    python3 maint_window_plan.py selftest

`collect` writes a snapshot of whitelisted fields (no keys, no peer addresses): two
`server_info` samples 120 s apart, the public VHS agreement record, the scoring round
list and the reboot-pending flag. `audit` turns a snapshot into 13 checks.

| Check | Rule (defaults) |
| --- | --- |
| C01 node state | proposing, else NO-GO |
| C02 validated ledger age | <= 10 s, else NO-GO |
| C03 peers | >= 10, else WAIT |
| C04 amendment blocked | false, else NO-GO |
| C05 ledger interval | measured from the two samples; 2-6 s, else WAIT |
| C06 expected missed validations | ceil((outage + resync 120 s) / interval) |
| C07 24 h agreement after outage | >= 0.99, else WAIT |
| C08 30-day agreement after outage | >= 0.995, else WAIT |
| C09 quorum margin while away | other proposers - quorum: >= 3 GO, 1-2 WAIT, < 1 NO-GO |
| C10 flag ledger clear of outage | no 256th ledger within the outage +/- 60 s, else WAIT with the delay to use |
| C11 scoring round distance | latest round COMPLETE and next expected round >= 24 h away, else WAIT |
| C12 reboot-pending state known | informational; UNKNOWN if the flag could not be read |
| C13 data freshness | snapshot <= 900 s old, VHS within 40 ledgers of sample 1, else WAIT |

Any missing input makes its check UNKNOWN, never GO. Overall = worst check
(NO-GO > UNKNOWN > WAIT > GO); exit code 0 GO, 1 WAIT, 2 NO-GO, 3 UNKNOWN.

Files: `maint_window_plan.py` (tool), `fixtures/cases.json` (40 cases, expected status of
all 13 checks written out; made by `make_cases.py`), `mutants.py` (11 rule-breaking
mutants the self-test must catch), `crosscheck.sh` (recomputes every number with jq +
awk), `run_live.sh` (one transcript-style run with before/after `docker inspect`),
`maintenance_window_runbook.md`, `sample/` (a real run: snapshot, results, transcript;
home path shortened to `~`).

Python 3 standard library only; `crosscheck.sh` needs jq and awk.
