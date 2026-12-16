# ssh-access-audit

Read-only audit of who gets into a validator host over SSH and how exposed remote access is.
Python 3 standard library only; nothing is installed and nothing on the host is changed.

`ssh_access_audit.py` works in two steps, so the audit can be repeated and tested offline:

| Step | What it does |
| --- | --- |
| `collect DIR [--hours 168] [--sudo]` | Saves a snapshot: `sshd -T` (effective settings), the sshd and sudo journal for the window, `authorized_keys` as key type + SHA-256 fingerprint only, `ss -Htln`, `ufw status verbose`. |
| `audit DIR [--config F] [--json F]` | Reads a snapshot and prints 14 checks as PASS / WARN / FAIL / UNKNOWN, a login table and a sudo table. |
| `known-keys DIR` | Prints a `known_keys` config snippet from the snapshot, for the operator to review and keep. |
| `selftest CASES_DIR` | Audits generated fixture snapshots against `cases.json`. |

The snapshot holds raw addresses, user names and fingerprints: keep it private (`chmod 700`).
`audit` prints them only as short salted hashes (`src_…`, `user_…`, `key_…`; `root` stays `root`),
sudo commands only as the program name without arguments. `--no-redact` shows real values locally.

## Checks

| Id | Check | FAIL | WARN |
| --- | --- | --- | --- |
| C01 | root login over SSH | `permitrootlogin yes` | root may log in with a key |
| C02 | password login | `passwordauthentication yes` | keyboard-interactive still on |
| C03 | auth tries per connection | | `maxauthtries` above `max_auth_tries` |
| C04 | accepted logins | a login by password or keyboard-interactive | a method other than publickey |
| C05 | login keys still authorized | | a key was used that is in no `authorized_keys` file now |
| C06 | authorized keys are known | a key is authorized or was used that is not in `known_keys` | |
| C07 | new login source | | a source first logged in during the last `new_source_hours` |
| C08 | failed-attempt rate | | failed attempts per hour at or above `fail_rate_warn_per_hour` |
| C09 | failures before a login | | a source had `fail_then_accept_min` or more failures before its first login |
| C10 | connection throttling | | sshd hit `MaxStartups` and dropped connections |
| C11 | sudo activity | a user NOT in sudoers tried sudo | refused sudo attempts |
| C12 | listening ports | an admin port listens beyond loopback | a port outside `allowed_public_ports` listens beyond loopback |
| C13 | host firewall | an admin port is allowed from anywhere | ufw inactive, default allow, or an extra port open to anywhere |
| C14 | SSH source restriction | | the SSH port is open to any source address |

Missing data is always UNKNOWN, never PASS: a file that was not collected or is empty, a setting
line that is absent, no `known_keys` list, a window too short to judge "new". A journal that holds
the marker `-- No entries --` counts as collected with zero events.

A failed attempt (C08, C09) is one of: an `Invalid user … from` line, a connection that ended
before authentication for an existing user (`Connection closed by` / `Disconnected from` /
`Disconnecting authenticating user`), or a `Failed <method> for <existing user>` line.

Exit codes: 0 all PASS, 1 a WARN or UNKNOWN, 2 a FAIL, 3 self-test failed, 4 usage error.

## Config (JSON, all optional)

```json
{
  "allowed_public_ports": [22, 2559],
  "admin_ports": [5005, 6005, 6006, 50051],
  "max_auth_tries": 6,
  "fail_rate_warn_per_hour": 300,
  "new_source_hours": 24,
  "fail_then_accept_min": 5,
  "known_keys": ["SHA256:..."],
  "known_sources": ["<your office or VPN range in CIDR form>"]
}
```

## Use

```bash
python3 ssh_access_audit.py collect run/snapshot --hours 168 --sudo
python3 ssh_access_audit.py audit run/snapshot --json run/result.json
./crosscheck.sh run/snapshot run/result.json     # recount with grep/awk
./run_live.sh postfiatd 168                      # everything above plus before/after state
```

## Tests

```bash
python3 make_fixtures.py /tmp/fx && python3 ssh_access_audit.py selftest /tmp/fx   # 67 cases
python3 mutants.py                                                                # 37 mutants
```

`make_fixtures.py` writes one snapshot per case (each changes one thing in a clean snapshot) and
`cases.json` with the expected status of all 14 checks, the exit code and, for some cases, exact
counts. Fixtures are generated, not stored, so the repository holds no address literals.
`mutants.py` breaks one rule at a time in a copy of the tool; the self-test must fail on each.

## Files

- `ssh_access_audit.py`, `make_fixtures.py`, `mutants.py`, `crosscheck.sh`, `run_live.sh`
- `ssh_access_runbook.md`: what each result means and what to do
- `sample/`: a redacted live run on a Post Fiat testnet validator host (2026-12-16):
  `live_transcript.txt`, `result.txt`, `result.json`, `result_known.txt`, `before.txt`,
  `after.txt`, `selftest_output.txt`, `mutants_output.txt`, `findings.md`

## Limits

- Reads ufw only. A cloud firewall in front of the host is not visible; C14 says what ufw allows.
- Reads the journal only for the window given; "new source" means new within that window.
- `authorized_keys` options are not parsed, except a count of lines with a forced command.
- Hashes are salted per snapshot, so ids differ between snapshots on purpose.
