# Amendment readiness and voting audit — runbook

`amendment_audit.py` answers: *is this node at risk of becoming amendment-blocked, is any
amendment about to activate, and how does this node vote?* It reads saved RPC responses
(or RPC URLs) only: `feature` with no parameters, `ledger_entry` for the Amendments
singleton (`7DB0788C…6EF4`) at the validated ledger, and `server_info`. It never sends a
vote, a veto or any admin write. Python 3 standard library only.

```bash
sudo bash run.sh /tmp/amend-out        # collect 5 snapshots + report.json (needs docker for the admin view)
bash crosscheck.sh /tmp/amend-out      # independent jq re-count of every number in report.json
python3 selftest.py                    # offline fixtures, 13 cases incl. negative controls
python3 amendment_audit.py --local-url http://127.0.0.1:5005 --format text   # quick look, any endpoint
```

`run.sh` takes the admin view from **inside** the container (`docker exec postfiatd curl
127.0.0.1:5005`) and pipes it to the host; nothing is written in the container. It trims the
saved `server_info` to `build_version`, `server_state`, `amendment_blocked` after the audit,
so the snapshot folder carries no host or peer details. Settings: `CONTAINER`, `ADMIN`,
`PUBLIC_URL` (default `https://rpc.testnet.postfiat.org`). Validator keys in the report are
shortened (`nHDxxx…abcd`).

Exit codes: 0 PASS, 1 WARN, 2 FAIL, 3 UNKNOWN (local `feature` or `ledger_entry` unreadable).

## Checks

| Check | PASS | WARN | FAIL |
| --- | --- | --- | --- |
| `enabled_set_consistency` | `feature` enabled set == ledger `Amendments` | sets differ | — |
| `enabled_unsupported` | none | — | an enabled amendment is `supported:false`, or a ledger amendment is unknown to this build |
| `amendment_blocked` | flag absent/false | `server_info` unreadable | `amendment_blocked: true` |
| `majorities` | no `Majorities` | a supported amendment holds a majority (shows since / expected activation) | an **unsupported** amendment holds a majority |
| `supported_not_enabled` | informational list with this node's vote, `count`, `threshold` | — | — |
| `vote_settings` | admin view (votes visible) | vote fields missing: endpoint is not admin | — |
| `public_crosscheck` | public node agrees (enabled set, Amendments, Majorities count) | differs, or a public source is unreachable | — |
| `fetch` | — | — | UNKNOWN: required local source unreadable |

Expected activation = `CloseTime` + 946684800 (Ripple epoch) + `--majority-hours`
(default 336 h, the upstream rippled default). The Post Fiat majority period is not
published in a form this tool reads; treat the date as an estimate.

## Runbook

**A `Majorities` entry appears (WARN).**
1. Run the audit again an hour later: a majority that drops out (falls below threshold)
   disappears from the list and resets its clock.
2. Check `supported` for that row. `true`: the node will keep validating after activation;
   read the amendment's release notes for behaviour changes and tell your users the expected
   date. Nothing to change on the node.
3. If you want to change your vote, that is an admin write (`feature <name> accept|reject`
   or the `[veto_amendments]`/`[amendments]` config) and a policy decision for the operator;
   this tool deliberately does not do it.

**An unsupported amendment holds a majority (FAIL).** The node will become
amendment-blocked when it activates (expected date in the report).
1. Find the first postfiatd release that supports it (release notes / image tags).
2. Plan the upgrade **before** the expected activation, in a maintenance window, one change
   at a time, with a rollback image pinned by digest. Upgrading is a restart: schedule it.
3. Re-run the audit after the upgrade: the row must show `supported: true`.

**`amendment_blocked: true` or `enabled_unsupported` (FAIL).** The node no longer follows
the validated chain and its validations do not count.
1. Confirm with `server_info` (`amendment_blocked`, `server_state`) and the public
   cross-check: the rest of the network has moved on.
2. Upgrade to a release that supports every amendment in the ledger `Amendments` list (the
   report names the unknown hashes). There is no config-only fix.
3. After the upgrade, wait for `server_state: proposing` / `full` and re-run the audit.

**`vote_settings` WARN.** The local URL is not an admin connection, so `vetoed`/`count`
are hidden. On the Docker host this was tested on, port 5005 reached from the host gave the
non-admin view while the same call inside the container gave the admin view (likely because
the request arrives from the Docker bridge address, not 127.0.0.1); use `run.sh` (docker exec).
