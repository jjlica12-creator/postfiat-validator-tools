# rpc-fieldref

Two things:

1. **[REFERENCE.md](REFERENCE.md)**: a field reference for the read-only admin RPC calls a validator operator uses day to day (`server_info`, `server_state`, `peers`, `validators`, `validator_list_sites`, `consensus_info`, `feature`, `fee`, `ledger` closed and validated, `ledger_closed`, `ledger_current`, `get_counts`, `validator_info`). For each call: what it is for, which response fields matter, what a healthy value looks like and what to do when it is off.
2. **`rpc_doctest.py`**: a checker that reads the field paths and JSON types out of the tables in `REFERENCE.md` and tests each one against real responses, either saved samples or one live run against a node. A documented field that is missing or has another type makes it exit 1, so the reference cannot quietly go stale when the server changes.

Everything is read-only. The checker can send only the 13 methods in its `READ_ONLY` list, with exactly the parameters listed there; a reference that names anything else (`stop`, `feature` with a `vetoed` parameter, `ledger` with `full`) is refused before a single request goes out.

## Files

| File | What it is |
| --- | --- |
| `REFERENCE.md` | The reference. Written by hand; every table row is machine-checked. |
| `rpc_doctest.py` | `paths`, `check`, `report`. Python 3.8+ standard library only. |
| `samples/` | Redacted, trimmed responses of the 14 calls from a `postfiatd` 1.0.9 validator, and `INDEX.json` (call, parameters, hash, what was trimmed). |
| `selftest.py` | Offline tests. Includes negative controls that remove, then retype, every confirmed field of every sample, one at a time. |
| `fake_rpc.py` | A stand-in node for the self-test: answers a request from the saved samples. |
| `mutants.py` | Breaks the checker in one place at a time and confirms the self-test fails on each through a failed check. |
| `run_live.sh` | One live run on a validator host, every command echoed. |
| `sample-run/` | Output of the run on a real validator: `live_run.txt`, `live_result.json`, `samples_result.json`, `FINDINGS.md`, the self-test and mutant output, and `first_live_run_before_fix.txt` (the first run, which found one wrong row). |
| `SHA256SUMS` | Hashes of every file in this folder. Check with `cd rpc-fieldref && shasum -a 256 -c SHA256SUMS`. |

## Use

```bash
python3 rpc_doctest.py paths --reference REFERENCE.md              # what the reference names; sends nothing
python3 rpc_doctest.py check --reference REFERENCE.md --samples samples
python3 selftest.py && python3 mutants.py                          # offline
```

On a validator host (the admin port must be reachable; this example goes through Docker):

```bash
python3 rpc_doctest.py check --reference REFERENCE.md \
  --live-exec "sudo docker exec -i postfiatd curl -s -m 10 localhost:5005 -d @-" \
  --save-samples my-samples --out live_result.json
bash run_live.sh my-run        # the same, plus a samples check, findings, a negative control and scans
```

`--live-exec` is any command that takes a JSON-RPC body on stdin and prints the response. `--live-url http://localhost:5005` works when the admin port is reachable directly.

Exit codes: 0 every documented field is present with the documented type, 1 at least one missing field, type mismatch or failed call, 2 the reference or the arguments are invalid (nothing is sent).

## What the checker reports

Each documented field gets one status:

| Status | Meaning | Changes the exit code |
| --- | --- | --- |
| OK | Present in every place the path points to, with a documented type | no |
| MISSING | A required field is absent in at least one place | yes |
| TYPE_MISMATCH | Present with a type the reference does not list, or the path expects an array or object and finds something else | yes |
| ABSENT_OPTIONAL | Marked optional and not in this response. Not confirmed, not wrong | no |
| UNVERIFIED_EMPTY | The array or object the path goes through is empty, so nothing could be checked | only with `--strict` |
| NOT_CHECKED | The call itself failed (`CALL_FAILED`), so none of its fields were looked at | yes, through the failed call |

It also lists "extra paths": fields in the response that no table row names. They do not change the exit code. They are how a new field in a new server version shows up.

Type rules: `number` in the reference accepts a whole number or a fraction; `integer` accepts only a whole number; `true`/`false` is never an integer.

## The format the checker reads

A call section is a `## ` heading, a `Request:` line with the JSON request in backticks, a `Sample:` line with the sample file in backticks, and a table whose first cell is a path in backticks and whose second cell is the type:

```
| `result.peers[].latency` | integer | ... | ... |
| `result.features.*.vetoed` | boolean or string, optional | ... | ... |
```

`[]` is every element of an array, `*` is every key of an object. Add `, optional` for fields that are not always sent. Anything else in the file is prose and is ignored.

## Saved samples and redaction

`--save-samples` writes each response after replacing: values of `hostid`, `pubkey_node`, `pubkey_validator`, `public_key`, `master_key`, `ephemeral_key`, `manifest`, `address`, `pubkey_publisher`, `peer_id`, `server_domain`, `domain`; the port list; any node public key or IP address inside any string; object keys that are node public keys or consensus peer ids. Shapes and JSON types are kept. Long arrays (peers) and long objects with hash keys (amendments) are cut to `--trim` items, keeping the items that show field names not seen yet, so optional fields stay in the sample.

The live check itself runs on the unredacted responses in memory and writes only paths, types and counts.

## Result of the run in `sample-run/`

From `sample-run/FINDINGS.md`, which `rpc_doctest.py report` writes from the two result files:

- 14 calls, 13 methods, 220 documented fields. On the live node and on the saved samples alike: 217 OK, 0 missing, 0 type mismatch, 3 optional fields not present, 0 unverifiable, 0 failed calls.
- The 3 optional fields not seen are the ones that only appear in trouble: `closed_ledger` and `amendment_blocked` in `server_info`, `last_refresh_message` in `validator_list_sites`.
- 60 response paths are not named by the reference (listed in `FINDINGS.md`): 25 in `server_state`, which repeats much of `server_info`; 18 in `get_counts`, mostly internal object counts; 7 and 2 in the two `ledger` calls; 4 in `server_info`; and 4 in `consensus_info`, the `disputes` entries of a round in which validators disagreed about a transaction. The reference does not cover `disputes` yet.

The first live run (`first_live_run_before_fix.txt`) exited 1: the reference said `vetoed` is on every amendment, and the node sends it only for amendments that are not enabled yet (missing in 64 of 101). The row was corrected to optional with that explanation, and the run repeated.

## Limits

- One server version and one healthy validator. Rows for fields that appear only in trouble are from how rippled-family servers behave and are marked optional; the checker has not seen them.
- `consensus_info` changes several times a second. One call confirms only the fields of the consensus phase it hits; in the sample run's negative control, taken seconds later, 5 more of its optional fields were absent.
- The checker proves presence and type. It cannot prove that the "healthy" and "if it is off" columns are right.
- A path cannot name a key that itself contains a dot. No call here needs one.
