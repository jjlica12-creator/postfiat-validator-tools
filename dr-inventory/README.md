# dr-inventory

`validator_dr_inventory.py` lists everything you need to back up or recreate to rebuild a
Dockerized `postfiatd` validator on a new host. It writes one JSON file and changes nothing.

## What it records

| Section | Contents |
| --- | --- |
| `host` | OS, kernel, CPU count, RAM, root disk, Docker and Compose versions. Hostname is not recorded. |
| `container` | Image tag, image ID and repo digest, entrypoint/cmd, user, restart policy, network, port bindings, log driver, resource limits, Compose labels, env var **names** only, StartedAt/RestartCount, and `build_version` + `server_state` from the admin RPC. |
| `container.mounts` | Each mount with role (config / data / log). Config dirs list their files; data and log dirs give total size and file count. |
| `compose` | Compose file(s) and working directory, from the container's Compose labels. |
| `ports` | Published ports, loopback vs public, and whether `ss` sees them listening. |
| `systemd` | Units matching `--unit-globs`: hash, enabled/active, `OnCalendar`, `ExecStart` targets, `EnvironmentFile` paths (presence only). |
| `cron` | Root crontab (line count + hash only) and `/etc/cron.d`. |
| `monitoring_scripts` | Files in `--script-dirs` matching `--script-globs`, hashed. |
| `secret_paths` | `--secret-path` entries: presence, mode, owner only. |
| `backup_plan` | Ordered list: back up, back up encrypted, recreate (resync / pull by digest), or optional. |

## Secret handling

- Files whose names match secret patterns (`*.cfg`, `.env`, `*token*`, `*key*`, `*seed*`,
  `*secret*`, `*wallet*`, `*.pem`, ...) or sit under `--secret-path` are **never opened**:
  only presence, size, mode, owner and mtime are recorded, `sha256` is `null`.
  `postfiatd.cfg` holds `[validator_token]`, so it is always treated as secret.
- Secret files readable by other users get a `warning`; group-readable ones are listed.
- Before writing, the JSON is scanned for node keys, seeds, `[validator_token]`, bot tokens
  and private-key headers. If anything matches, it exits 3 and writes nothing.

## Usage

```bash
python3 validator_dr_inventory.py --self-test            # no Docker needed; canary secret must not leak
sudo python3 validator_dr_inventory.py --out inventory.json
sudo python3 validator_dr_inventory.py --container mynode --rpc-port 0 \
    --secret-path /etc/myvalidator --script-globs 'myval*' --out inv.json
```

Python 3.8+ standard library. Uses only `docker inspect`, `docker version`, `docker exec <c>
curl` (server_info, 2 fields kept), `systemctl is-enabled/is-active`, `crontab -l` and `ss`.

## Rebuild checklist (template)

0. **Never run two nodes with the same validator token at once.** Confirm the old host is
   stopped in the provider console first, or issue a new token from the offline master key.
1. New host: same OS, CPU/RAM/disk at least equal to `host` in the inventory; open only the
   peer port (2559/tcp) publicly.
2. Install Docker + Compose; recreate groups/owners that `secret_paths` and units need.
3. Restore the Compose directory and the encrypted secret files with the recorded modes.
4. Pull the image **by the digest** in `container.image_repo_digests` (tags move).
5. `docker compose up -d`; wait for `server_state` = `proposing`.
6. Check: build version, expected validator public key, peers, validated ledger age,
   `amendment_blocked` false, admin ports on 127.0.0.1 only.
7. Restore scripts and units; enable exactly the units that were enabled before.
8. Re-run this script on the new host and diff the two JSON files with `jq`.

The ledger database does not need a backup when `online_delete` is set: the node resyncs.
Measure your real time-to-proposing at a planned upgrade and write it into your runbook.
