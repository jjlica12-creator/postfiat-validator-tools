# host-drift

A read-only drift detector for a Docker-based Post Fiat validator host. It takes a
fingerprint of the things that define how the validator runs, and later tells you what was
added, removed or changed. The aim is to notice an unplanned change (an edited unit file, a
disabled timer, a new image, an opened port, a restart) before it costs agreement score.

Python standard library only. It changes nothing on the host; the only files it writes are
its own snapshot and result.

## Use

```
python3 host_drift.py snapshot --out baseline --docker-cmd "sudo -n docker"
# ... later ...
python3 host_drift.py snapshot --out now --docker-cmd "sudo -n docker"
python3 host_drift.py compare baseline now --out result      # add --all to list every item
```

Exit code of `compare`: `0` no drift, `1` drift found, `2` no drift seen but some items are
UNKNOWN, `3` bad input (unreadable snapshot, or the two snapshots used different configs).

## What is recorded

| Kind | Default items | Recorded | Compared |
| --- | --- | --- | --- |
| file | `postfiat*` unit and timer files, their `*.wants` links (enabled state), `/usr/local/bin/postfiat*`, the compose file, `/etc/docker/*.json`, sshd drop-ins, apt auto-upgrade settings | type, SHA-256 (or link target), mode, owner, group, size, mtime | type, SHA-256, link target, mode, owner, group |
| secret | `.env`, `postfiatd.cfg*`, `/etc/postfiat/*` | type, mode, owner, group, size, mtime. **Never opened.** | all of those |
| fact | image id, image name, command, entrypoint, user, restart policy, network mode, port bindings, mounts, memory and CPU limits, privileged, added capabilities, log settings, start time, restart count, **names** of environment variables, Docker server version, kernel release | value | value |
| group | each glob pattern | whether its directory could be listed, and the match count | listable or not |

The item list is a small JSON config (`--config my.json` replaces keys of `DEFAULT_CONFIG`
in the script). Globs are single-directory: wildcards in the file name only.

## Statuses

| Status | Meaning |
| --- | --- |
| UNCHANGED | present and readable in both snapshots, every compared field equal |
| CHANGED | present in both, at least one compared field differs (the fields are listed with old and new value) |
| ADDED | not in the baseline, present now |
| REMOVED | in the baseline, gone now |
| UNKNOWN | could not be checked: unreadable in either snapshot, its directory could not be listed, the docker command failed, a field was missing, or a named file is absent in both snapshots. UNKNOWN is never reported as UNCHANGED. |

## Limits

- A secret file rewritten with the same size and the same mtime is not seen, because secrets
  are never opened (test case `limit_secret_same_size_same_mtime`).
- A changed VALUE of a container environment variable is not seen, because values are never
  recorded; a changed set of variable names is (`limit_env_value_change`, `env_name_added`).
- Run as a normal user, directories only root can list are UNKNOWN. Run it with sudo to cover
  them; it still only calls `lstat()` on secrets.
- The baseline is an ordinary file. Keep its SHA-256 (or a copy) off the host if you want to
  know that the baseline itself was not edited.
- It reports drift; it does not say whether a change was planned. That is the operator's log.

## Tests

- `python3 selftest.py`: 44 fixture cases. Each builds a small fake host in a temp folder,
  takes a baseline, applies one named change, takes a second snapshot and compares. The
  status of every item is asserted, not only the changed one. Each case also checks that no
  secret canary string and no secret hash reaches a snapshot or result.
  Named negative controls: `changed_unit_file`, `removed_timer`, `added_script`,
  `changed_image_digest`, `secret_permission_change`, `unreadable_item` (and 38 more).
- `python3 mutants.py`: 26 one-line breakages of the tool (for example "unreadable counts
  as unchanged", "secret content is hashed", "drift exits 0"); each must make the self-test
  fail by an assertion, not by a crash. The failing cases are printed.
- `crosscheck.sh SNAPSHOT_DIR "sudo -n docker"`: re-checks a snapshot on the host without
  Python, using `sha256sum`, `readlink`, `stat`, `uname`, `docker inspect` and `jq`.
- `run_live.sh baseline|later`: the wrapper used for the sample run; it prints each command
  before its output.

Tested with Python 3.12 (Ubuntu 24.04) and 3.13 (macOS). The permission cases need a
non-root user and are reported as SKIP (overall failure) when run as root.

## Sample run

`sample/result.txt` is the compare output from a testnet validator host (two snapshots about
9 minutes apart, run as a normal user). What it showed:

- 92 of 93 items UNCHANGED, 0 changed, 0 added, 0 removed; verdict INCOMPLETE (exit 2).
- 1 UNKNOWN: the directory with the alert settings is readable by root and one group only,
  so a normal user cannot list it. The tool reports that as UNKNOWN instead of "no change".
- The independent cross-check matched all 80 values (49 file hashes, 12 links, 3 secret
  `stat` lines, 7 facts, 9 group counts). With one hash and one fact altered in a copy of the
  snapshot, it reported exactly those 2 mismatches and exited 1.
- Container start time and restart count were the same before and after: nothing was
  restarted.

See [RUNBOOK.md](RUNBOOK.md) for what to do with each kind of drift.
