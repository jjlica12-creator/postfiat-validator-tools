# alert-catalogue

An alert catalogue for Post Fiat validator operators, and a checker that proves each alert
fires when it should and stays quiet when it should not.

1. **[CATALOGUE.md](CATALOGUE.md)**: 21 alert conditions (not proposing, validated ledger stale, few peers, amendment blocked, an unsupported amendment with a majority, validator list close to expiry or not active, quorum unreachable, thin quorum margin, slow consensus, agreement drop over 1 hour and 24 hours, disk, memory, swap, and more). For each: the exact source command and field, the suggested threshold and the reason for it, what it means, and the first steps to take, all of them read-only.
2. **`rules.json`**: the same catalogue as data. `CATALOGUE.md` is generated from it, so the document and the checker cannot drift apart.
3. **`alertcat.py`**: takes a snapshot of a validator, evaluates every rule on it, and replays every rule against recorded snapshots.

Everything is read-only. `collect` can send only four admin RPC methods (`server_info`, `validators`, `feature`, `validator_info`), each with empty parameters; it reads `/proc/meminfo`, calls `statvfs` on one path, and makes one GET to the public validator history service (VHS) for the agreement figures. It copies only a fixed list of fields into the snapshot, so no key, address or host id is stored. The validator's master public key is used once, in the VHS request, and is not written anywhere.

Python 3.8+ standard library only. `run_live.sh` also uses `jq` for its cross-check.

## Use

```bash
python3 alertcat.py replay                 # every rule against every recorded snapshot; offline
python3 selftest.py && python3 mutants.py  # offline tests (mutants.py takes about 6 minutes)
```

On a validator host (this example reaches the admin port through Docker):

```bash
python3 alertcat.py collect \
  --live-exec "sudo docker exec -i postfiatd curl -s -m 10 localhost:5005 -d @-" \
  --out snapshot.json
python3 alertcat.py eval --snapshot snapshot.json --out result.json
python3 alertcat.py report --result result.json --out FINDINGS.md
bash run_live.sh my-run   # the same, with a cross-check, a control, scans and hashes
```

`--live-exec` is any command that takes one JSON-RPC request on standard input and prints the response. `--no-vhs` skips the VHS request (the two agreement rules are then UNKNOWN). `--disk-path` chooses the file system to measure (default `/`; point it at the node's data directory if that is a separate disk).

`eval` prints one line per rule and exits 0 when nothing fires, 1 when something fires, 3 when nothing fires but something is UNKNOWN, and 2 on bad input. That makes it usable from cron or a systemd timer: alert on a non-zero exit.

## States

| State | Meaning |
| --- | --- |
| `FIRING` | The condition is true. |
| `OK` | The condition is false. |
| `UNKNOWN` | The snapshot does not hold what the rule needs (a call failed, a field is missing or has the wrong type). Never reported as OK. |
| `DISABLED` | Switched off in the config. |

One exception to "missing is never OK", by design: the node sends `amendment_blocked` only when it is true, so its absence means not blocked. The rule is UNKNOWN only when `server_info` as a whole is missing.

## Changing thresholds

Thresholds are suggestions. Put your own in a config file and pass it with `--config`:

```json
{"rules": {
  "low_peers": {"threshold": 8},
  "not_proposing": {"threshold": ["full", "proposing"]},
  "swap_high": {"enabled": false},
  "disk_low": {"severity": "critical"}
}}
```

Only `threshold`, `severity` and `enabled` can be set. An unknown rule name, an unknown key or a threshold of the wrong type is refused (exit 2) before anything is evaluated.

## How the alerts are tested

`fixtures/cases.json` lists 84 cases. Each is a synthetic snapshot in `fixtures/snapshots/`, built by `make_fixtures.py` from one of two healthy base snapshots and a small patch, with the exact set of rules expected to be FIRING and the exact set expected to be UNKNOWN.

| Kind | Cases | What it shows |
| --- | --- | --- |
| healthy | 2 | A normal validator, and one with every numeric value exactly on the quiet side of its threshold. Nothing fires, nothing is unknown. |
| fire | 32 | The rule fires, and no other rule does unless the case says so. |
| boundary | 15 | The value sits exactly on the threshold: the rule stays quiet. One or more for each of the 15 numeric rules. |
| unknown | 33 | The source is missing or has the wrong type: the rule is UNKNOWN. |
| scenario | 2 | A node two minutes after a crash (7 rules fire together), and a snapshot where nothing could be collected (all 21 UNKNOWN). |

`replay` fails if any case differs from its expectation, and also if any rule lacks a firing case, an unknown case or (numeric rules) a boundary case.

`selftest.py` (469 checks) runs the replay and then checks that the replay itself can fail: it flips the expectation of every firing, boundary and unknown case in turn, removes each rule's cases in turn, and moves each numeric threshold by one. It also checks that `CATALOGUE.md` matches `rules.json`, that removing any source field never leaves a rule OK, that all 86 commands in the catalogue are read-only (with 12 write or restart commands as controls that must be refused), the config handling, the collector against a stand-in node (`fake_node.py`, which logs the requests it receives), exit codes and bad input.

`mutants.py` breaks `alertcat.py` in 60 places, one at a time, and requires the self-test to fail each time through a failed check, not a crash.

## Sample run

`sample-run/` holds one run on a `postfiatd` 1.0.9 testnet validator:

| File | What it is |
| --- | --- |
| `live_run.txt` | Transcript of `run_live.sh`: tool hashes, container state before and after, the collection, the evaluation, a cross-check with `jq`, `/proc/meminfo` and `df`, a control, and scans for keys, addresses and the host name. |
| `snapshot.json` | The redacted snapshot. |
| `result.json`, `FINDINGS.md` | The evaluation and the report written from it. |
| `selftest_output.txt`, `selftest_on_validator_host.txt` | Self-test output on the development machine and on the validator host (identical). |
| `mutants_output.txt` | Output of `mutants.py`. |

## Limits

- One snapshot is one moment. Rules such as `slow_consensus` and `thin_quorum_margin` can fire on a single slow round; the catalogue says to take more readings before acting. The tool keeps no history and sends no notifications: run it on a schedule and wire the exit code to whatever alerts you.
- The thresholds were chosen for a 25-seat testnet with a quorum of 17 and ledgers every 3 to 5 seconds. The reason for each is in the catalogue so that you can judge it for your node.
- The agreement rules depend on the public VHS. If it is down or does not know the validator, they are UNKNOWN.
- The live HTTPS request to the VHS and the live `docker exec` are not covered by the offline self-test; the self-test covers the same code through a `file://` address and a stand-in node. The sample run is the live evidence.
- Not covered: clock offset, a version behind the newest release (see `patch-audit/`) and log error rates (see `log-triage/`).

`SHA256SUMS` lists every file in this folder: `shasum -a 256 -c SHA256SUMS`.
