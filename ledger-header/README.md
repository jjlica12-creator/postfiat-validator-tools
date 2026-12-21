# ledger-header

A reference to the ledger header of postfiatd 1.0.9 for validator operators, and a checker
that applies the same rules to headers saved from your own node. Read-only: the checker
never contacts a node, and the collector only uses the `ledger` RPC method.

- [`REFERENCE.md`](REFERENCE.md): what each field of the `ledger` reply means, how the
  ledger hash is built (with a worked example), the rules that tie one header to the next,
  why `close_time` is not the wall clock, and figures measured on a live validator. It is
  generated from [`fields.json`](fields.json); do not edit it by hand.
- [`ledgerhdr.py`](ledgerhdr.py): the checker. Python 3.8+, standard library only. It reads
  the hash layout and every constant from `fields.json`, the file the reference is made of.
- [`run_live.sh`](run_live.sh): reads every header in the node's newest `complete_ledgers`
  range from inside the container, runs the checker and cross-checks its figures with
  `jq`, the shell and `openssl`. Needs docker, python3, jq, xxd and openssl on the host.
- [`sample-run/`](sample-run/): output of a run on a testnet validator (899 headers), and
  in [`sample-run/earlier-read/`](sample-run/earlier-read/) an earlier read in which the
  node did not serve 7 ledgers of its own range.

## Use

```bash
# on the validator host (read-only; about 20 seconds for 900 ledgers)
bash run_live.sh postfiatd 5005

# or on saved replies of the ledger method, one JSON reply per line
python3 ledgerhdr.py check sample-run/headers.jsonl --json result.json
python3 ledgerhdr.py hash sample-run/headers.jsonl | head -n 3
```

`check` exits 0 when every rule is OK, 1 for a WARN or for anything that could not be
checked (printed as NOT CHECKED, SKIP or PART, never as a pass), 2 for a FAIL, 3 for
unreadable input.

| Rule | Checks |
| --- | --- |
| `hash` | `ledger_hash` equals the first half of SHA-512 over the prefix and the nine header fields |
| `parent_hash`, `parent_close_time` | each header carries the hash and close time of the one before |
| `close_time` | on the resolution grid and later than the parent, or parent + 1 s; without agreement only parent + 1 s |
| `resolution_value`, `resolution_step` | the resolution is one of 10, 20, 30, 60, 90, 120 and moves as the node's step rule says |
| `total_coins` | never rises |
| `close_flags`, `display`, `validated` | no unknown flag bits; the text fields show the same second; the node marked the ledger validated |
| `continuity`, `availability` | no gap in the file; no error reply such as `lgrNotFound` |

## Check it yourself

```bash
python3 selftest.py            # 68 cases, 2098 checks
python3 mutants.py             # 95 changes to the checker or the data file; each must fail the self-test
bash fetch_source.sh           # the 9 cited source files at tag v1.0.9, into .source/
python3 ledgerhdr.py refs --source .source    # 47 citations: file, line and expected text
python3 ledgerhdr.py doc --check              # REFERENCE.md is what fields.json generates
python3 make_cases.py && git status --short fixtures   # the cases rebuild to the same bytes
shasum -a 256 -c SHA256SUMS
```

Every case is a complete input file under `fixtures/cases/`, listed with its expected exit
code, grades, counts and flagged ledgers in `fixtures/cases.json`. Run any of them directly:

```bash
python3 ledgerhdr.py check fixtures/cases/real_40_ok.jsonl                 # exit 0
python3 ledgerhdr.py check fixtures/cases/real_tamper_total_coins.jsonl    # exit 2
python3 ledgerhdr.py check fixtures/cases/syn_no_agreement.jsonl           # exit 0
python3 ledgerhdr.py check fixtures/cases/syn_step_no_coarser.jsonl        # exit 2
```

`make_cases.py` builds the cases without importing the checker: it has its own copy of the
hash, the step rule and the time text, so the two implementations are compared with each
other. The `real_` cases are 40 neighbouring validated headers of the Post Fiat testnet
with one field changed; the `syn_` cases are made-up chains with correct hashes.

## What the sample run shows

On 2026-12-21 05:42 UTC a testnet validator (postfiatd 1.0.9) held ledgers 9088813 to
9089711. All 899 ledger hashes recompute (in Python and again with `openssl`), all 898
links hold, and every close time follows the rule. 273 ledgers (30.37 %) closed on the
10-second grid and 626 (69.63 %) carry parent + 1 s; no ledger lacked agreement on its
close time and the resolution was 10 s throughout. Mean pace 3.039 s per ledger; 166
ledgers held transactions and burned 1982 drops in total. The container's start time,
restart count, process id, image and a hash of its settings are the same before and after.

Seventeen minutes earlier the same node answered `lgrNotFound` for the 7 oldest ledgers of
its range and wrote `Missing node` errors to its log for exactly those ledgers; see
[`sample-run/earlier-read/`](sample-run/earlier-read/).

## Limits

- The live node had no ledger without close-time agreement and never left 10 s, so the
  no-agreement rule and the coarser and finer steps were exercised on constructed chains
  only, not on live data. The only non-OK live result is the `availability` WARN of the
  earlier read.
- A matching hash shows a header is consistent with itself and linked to its neighbours.
  It does not show that the ledger is the one the network validated; for that the node's
  `validated` mark and a comparison with another node are needed (see `ledger-history/`).
- `transaction_hash` and `account_hash` are taken as given. Recomputing them needs the
  whole transaction and state trees.
- The mean pace comes from rounded close times, so over N ledgers it can be off by up to
  about 10 s / N.
- Replies of API version 1 from one node over 45 minutes. Why the node listed ledgers it
  could not yet serve is not established.
- The settings hash in `run_live.sh` sorts the container's mounts by path, because Docker
  returns them in a changing order; the first version of the script did not and reported a
  change that was not there.

## What the mutation run found on its first pass

Five of 96 changes survived and showed missing cases: a step from 90 s to 120 s, a ledger
without agreement just before a multiple of 8 at 120 s, the longest run of parent + 1 s, a
header without display fields as the only finding, and a guard for a zero close time that
no input could reach (removed). Six changes are caught only because the changed tool stops
with an internal error on input it no longer rejects; the self-test counts that as a
failed check and `mutants.py` reports them as `crashed`.
