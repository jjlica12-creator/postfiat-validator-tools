# state-census

A census of one validated ledger's whole state, with a supply check, for any Post Fiat
(`postfiatd`) or other rippled-family node whose admin RPC you can reach.

`census.py` pages through `ledger_data` for one ledger pinned by its hash and reports:

- entries by type;
- **supply**: the sum of every account balance plus coins held in escrows and payment
  channels, against `total_coins` in the ledger header, and the coins burned since genesis;
- **owner counts**: the sum of `OwnerCount` against the owned entries actually present,
  account by account;
- **reserve**: accounts below their reserve, or close to it;
- **how balances are spread**: largest holders' share, size classes, median;
- **two ledgers compared**: entries added, removed and changed by type, and the fall in
  `total_coins` against the `Fee` of every transaction in the ledgers in between.

Read-only: the only RPC methods it calls are `ledger` and `ledger_data`. Python 3.8+
standard library, nothing to install. Account addresses are shortened on the host, before
anything is saved.

## Use

```sh
python3 census.py selftest                        # no node needed
python3 census.py collect --out raw.json          # newest validated ledger
python3 census.py report  --raw raw.json          # REPORT.md + result.json
```

Two ledgers (the older one must still be held by the node):

```sh
python3 census.py collect --ledger-hash OLDER_HASH --out rawA.json
python3 census.py collect --out rawB.json
python3 census.py fees --first A_PLUS_1 --last B --out fees.json
python3 census.py report --raw rawA.json --newer rawB.json --fees fees.json
python3 census.py check  --raw rawA.json --newer rawB.json --fees fees.json
```

`run_live.sh OLDER_HASH [container] [rpc-url]` does all of that in one recorded run and
shows that the container's state is the same before and after.

Exit codes: `selftest` 0 when every check passes; `fees` 1 when it had to stop at a ledger
the node no longer holds; `check` 1 when a regenerated file differs from the saved one.

## Sample run

[`sample-run/`](sample-run/) is one run on a testnet validator (postfiatd 1.0.9) on
2026-12-22: [`REPORT.md`](sample-run/REPORT.md), `result.json`, the compact inputs
`rawA.json`, `rawB.json`, `fees.json`, and [`transcript.txt`](sample-run/transcript.txt).

| | ledger A | ledger B |
| --- | --- | --- |
| index | 9113158 | 9113294 |
| hash | `C73265613DBDBCBC5DA195FABB04DC5BFFD80C1ED9897F77C228E3BA1117A9C2` | `D23457D72B85F34A88DAC5C6160589D1681847EC438F18A9552C5A8769848E6C` |
| state entries | 5,776 | 5,775 |
| sum of balances (drops) | 99,999,999,963,950,080 | 99,999,999,963,949,760 |
| `total_coins` (drops) | 99,999,999,963,950,080 | 99,999,999,963,949,760 |
| sum of OwnerCount / owned entries found | 335 / 335 | 334 / 334 |

What it showed for ledger B:

- The state total equals `total_coins` to the drop. No escrow or payment channel exists.
  36,050,240 drops (36.05 coins) have been burned, taking the initial supply as 10^17 drops.
- 5,246 of the 5,775 entries are accounts. 141 accounts own something: 282 NFT pages,
  45 NFT offers, 3 offers and 4 trust-line sides. Every account's `OwnerCount` matches.
- One account holds 97.0000 % of all coins, the largest ten 99.4831 %. The median account
  holds 14.99999 coins; 4,907 accounts hold between 10 and 100.
- 5 accounts are below their reserve (by 10 to 168 drops) and 118 are less than one coin
  above it.
- From A to B (136 ledgers, 412 s): 15 accounts, one NFT page and one `LedgerHashes` entry
  changed, one NFT page was removed, nothing was added. `total_coins` fell by 320 drops,
  equal to the `Fee` of the 32 transactions in those 136 ledgers, ledger by ledger.

Check the sample without a node:

```sh
python3 census.py selftest
cd sample-run
python3 ../census.py check --raw rawA.json --newer rawB.json --fees fees.json
python3 -c "import json; r=json.load(open('rawB.json')); print(sum(int(o['bal']) for o in r['objects'] if o['t']=='AccountRoot'), r['ledger']['total_coins'])"
jq '[.rows[] | .[5] | tonumber] | add' fees.json    # 320
cd .. && shasum -a 256 -c SHA256SUMS
```

## Raw file

One row per state entry: `t` type, `id` (first 16 hex characters of the SHA-256 of the
entry's ledger index, so the same entry has the same `id` in two files), `h` (short hash of
the whole entry, so any changed field shows as "changed"). Accounts add `a` (shortened
address), `bal` (drops), `oc` (OwnerCount), `seq`. Other entries add `own`: the accounts
whose OwnerCount they count toward, with the rule used. `fees.json` rows are
`[ledger_index, ledger_hash, parent_hash, total_coins, transactions, sum of Fee]`.

## Limits

- The tool does not rebuild the state tree, so it does not recompute `account_hash`. That
  every entry was read rests on the node's paging; the balances adding up to `total_coins`
  is the independent sign that no account was missed.
- Owner-count rules were exercised on live data only for the four owned types this ledger
  has (NFT page, NFT offer, offer, trust line). Escrow, payment channel, check, ticket,
  deposit preauthorisation and signer list are covered by the self-test's constructed
  ledgers only. Any other type falls back to its `Account` or `Owner` field and is named
  as "generic rule" in the report.
- The initial supply (10^17 drops) is an assumption; change it with `--initial-drops`.
- `collect` keeps the whole state in memory: fine for a testnet of thousands of entries,
  not meant for a ledger with millions.
- The older ledger must still be in the node's `complete_ledgers`. A node with online
  deletion keeps well under an hour here, so collect both ledgers in one sitting.
- Shortened accounts are labels for reading, not identities: use `id` to follow an entry.
