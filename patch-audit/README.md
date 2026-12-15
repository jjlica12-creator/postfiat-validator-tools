# patch-audit

Read-only audit of a validator host's **OS patch state** and of the risk that **automatic
updates interrupt the validator**. For Ubuntu/Debian hosts (apt) that run the validator in
Docker. Python 3 standard library only. It never runs `apt update`, installs, restarts or
changes anything.

| File | What it is |
| --- | --- |
| `patch_audit.py` | `collect DIR` copies existing host state into a snapshot folder, `audit DIR` grades it, `run` does both, `selftest` runs offline. |
| `make_fixtures.py`, `fixtures/` | A synthetic healthy snapshot (`clean/`) and 23 cases (`cases.json`): each replaces or removes snapshot files and lists the expected status of every check and the exit code. |
| `mutants.py` | 19 copies of the script with one piece of logic broken; the self-test must fail on each one by a case assertion, not a crash. |
| `crosscheck.sh` | Re-reads every reported value on the host with plain shell commands (`stat`, `dpkg`, `apt list`, `grep`, `systemctl`, `docker inspect`, `jq`) and prints MATCH / MISMATCH. |
| `patch_window_runbook.md` | Paper runbook: planning a patch or reboot window for a validator. |
| `sample/` | Output of one live run (testnet validator, Dec 15, 2026). |

## Checks

| Check | PASS | WARN | FAIL |
| --- | --- | --- | --- |
| `C01_reboot_pending` | no `/var/run/reboot-required` | flag present | flag older than `--max-reboot-days` (30) |
| `C02_kernel_current` | running kernel is the newest installed (same flavour) | a newer kernel is installed but not running | |
| `C03_security_updates` | none pending | one or more packages upgradable from a `-security` pocket | |
| `C04_other_updates` | at most `--max-other` (100) pending | more | |
| `C05_package_lists_fresh` | lists refreshed within `--max-list-age-hours` (48) | older: the pending list may be wrong | |
| `C06_unattended_upgrades` | periodic update + unattended-upgrade on, both apt timers enabled and active, a security origin allowed | any of these off | |
| `C07_automatic_reboot` | `Unattended-Upgrade::Automatic-Reboot` off | | on: the host can reboot with no operator |
| `C08_docker_auto_upgrade` | Docker package not auto-upgraded (other origin, blacklisted, unattended off) or live-restore on | package can be auto-upgraded and live-restore is off | such an upgrade is pending now |
| `C09_containerd_auto_upgrade` | as C08, or `docker.service` does not require `containerd.service` | exposed, coupled, live-restore off | such an upgrade is pending now |
| `C10_needrestart` | not installed, list-only mode, or `docker` excluded in `override_rc` | it may restart Docker after a library upgrade | |
| `C11_container_restart_policy` | `always` / `unless-stopped` | `on-failure` | `no` |
| `C12_upgrade_activity` | unattended-upgrades ran within `--max-uu-idle-days` (3) | on, but no recent run | |

A check whose input is missing is `UNKNOWN`. Exit code: 0 all PASS, 1 any WARN or UNKNOWN,
2 any FAIL, 3 usage error. Output: text on stdout, JSON with `--json FILE`.

## Why C08 matters
On Ubuntu the `docker.io` package restarts the Docker daemon when it is upgraded, and
unattended-upgrades installs from the `-security` pocket by default. With Docker's
`live-restore` off (the default), a daemon restart stops every container. So a Docker
security update can stop a validator at the daily upgrade time with nobody watching; the
restart policy then decides whether it comes back. Options, all operator decisions:
add the Docker packages to `Unattended-Upgrade::Package-Blacklist` and upgrade them in a
planned window, or turn on `live-restore` (takes effect on a daemon reload; Docker supports it
across patch releases, not every major upgrade).

## Use
```
python3 patch_audit.py selftest
python3 mutants.py
sudo python3 patch_audit.py run --container postfiatd --json result.json
# or in two steps, so the snapshot can be kept and re-audited anywhere:
sudo python3 patch_audit.py collect snap --container postfiatd
python3 patch_audit.py audit snap --json result.json
sudo ./crosscheck.sh result.json postfiatd
```
`sudo` is needed only for `docker info` / `docker inspect`. The snapshot holds apt
configuration, package lists, the apt history and unattended-upgrades log, kernel names,
needrestart configuration, the Docker live-restore flag, docker.service dependencies, and
the container's restart policy and start time. It reads no validator configuration, no
environment variables and no keys.

## Limits
- Debian-family hosts only. `Origins-Pattern` entries with keys other than origin, archive
  (suite), codename, label and component are ignored rather than guessed.
- "Can be auto-upgraded" means: an allowed, non-frozen pocket of the package's origin is
  configured. It does not predict when an update will be published.
- C09 trusts the `docker.service` unit dependencies; it does not test a containerd restart.
- Pending-update age is not known from `apt list`, so C03 has no FAIL level.

## Sample result (testnet validator, Dec 15, 2026)
| Check | Status | Finding |
| --- | --- | --- |
| C01 | WARN | reboot pending 5.8 days (kernel, libc6, dbus, linux-base) |
| C02 | WARN | running 7.0.0-1018-aws, newest installed 7.0.0-1021-aws |
| C03 | WARN | 1 security update not installed (libarchive13t64) |
| C04 | PASS | 15 non-security updates pending |
| C05 | PASS | package lists 16.0 h old |
| C06 | PASS | unattended-upgrades on, 4 allowed origins |
| C07 | PASS | automatic reboot off |
| C08 | WARN | docker.io is auto-upgradable from the security pocket, live-restore off, blacklist empty |
| C09 | PASS | docker.service only `Wants` containerd.service |
| C10 | PASS | needrestart excludes `^docker` |
| C11 | PASS | restart policy `unless-stopped` |
| C12 | PASS | 40 apt transactions in 30 days, 38 unattended, none touched the container runtime |
