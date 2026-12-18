# Runbook: a validator's outside dependencies

One page. For each dependency: how long the validator keeps working without it, how
`dep_probe` shows the problem, and what the operator does. Times marked (measured) come
from the sample run in `sample/`; the others follow from how the software works and
should be checked on your own host.

| Dependency | Check ids | Validator keeps working for | Operator response |
| --- | --- | --- | --- |
| Validator-list (UNL) site | `vl1.refresh`, `unl_site_1.*` | Until the cached list expires. The node keeps the last list it fetched; read the expiry with the admin `validators` RPC (`validator_list.expiration`). On the sample host the operator's health report showed 490 days left at the time of the run. After expiry the node trusts no validators and stops validating. | Nothing urgent while the cached list is far from expiry. Confirm from a second network that the site is down for everyone, tell the publisher, and re-run the probe every hour. Act (ask the team for a mirror URL) once expiry is less than 7 days away. Do not edit the list or keys by hand. |
| DNS resolvers | `dns.resolvers`, every `*.dns` | Indefinitely for consensus: peers are connected by address. What stops at once: validator-list refresh (see row above), monitoring reads and alert delivery. | Check `resolvectl status` and `resolvectl query <name>`. If the single upstream resolver is the cloud provider's own, it is already redundant behind one address; a second resolver is optional. Do not restart the validator for a DNS fault. |
| Time sources / clock | `time.sync`, `time.sources` | Hours to days. With no source the clock drifts at the host's frequency error: 5.6 ppm on the sample host = about 0.49 s per day (measured frequency, calculated drift), so about 5 hours to the 0.1 s WARN and 2 days to the 1 s FAIL. A clock several seconds off makes validations look late or early and agreement falls. | `chronyc sources -v` and `chronyc tracking`. One reachable source is enough to hold time; fix reachability (firewall, UDP 123 out) before the offset reaches 1 s. Never step the clock by hand while the node is running unless the offset is already hurting agreement. |
| Public RPC | `public_rpc.*` | Indefinitely. Only operator cross-checks use it. | Use the node's own RPC for checks until it is back. |
| Validation history service (VHS) | `vhs.*` | Indefinitely. Agreement and Dynamic UNL monitoring go blind or stale. | Fall back to local signals (`server_info` state, peers, validated ledger age). Treat agreement alerts as unknown, not as healthy. |
| Explorer / scoring data | `explorer.*` | Indefinitely. | Re-check scoring-round data after it returns. |
| Alert channel API | `alert_api.*` | Indefinitely, but a real outage would go unnoticed. | Check the host by hand at a fixed interval until alerts are back; consider a second channel. |

## Reading the result

- `FAIL` on `vl1.refresh` with `unl_site_1.*` all PASS: the site answers but the node rejects
  the list (status not `accepted` / `same_sequence`): look at `last_refresh_message` in
  `vl_sites.json` and at the node log. This is the urgent case if the cached list is near expiry.
- `*.cert` WARN (21 days or less) on a site you do not run: tell its operator; nothing to do on the host.
- `UNKNOWN` means the probe could not read something (for example the RPC command failed).
  Fix the probe run first; never read UNKNOWN as healthy. `sample/transcript-run1.txt` shows a real case.
- Exit codes: 0 PASS, 1 WARN, 3 UNKNOWN, 2 FAIL.
