# Negative UNL runbook for Post Fiat validator operators

What the Negative UNL is, how a validator gets on and off it, what it does to quorum on
Post Fiat, how to see whether your validator is affected, and what to do. Every rule
below is tied to the line of the node's source it comes from: `postfiatd` tag `v1.0.9`,
commit `32723c15e686a2088f2c83017a6ff909d93822cd`. A name in brackets such as [`flag_interval`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/ledger/Ledger.h#L426) is a citation;
[`refs.json`](refs.json) holds all of them as data and `python3 nunl.py refs --fetch`
compares each one with the source file. The `NegativeUNL` amendment is enabled on the
Post Fiat testnet (the `feature` call lists it as enabled).

## 1. What it is

The Negative UNL is a short list, kept in the ledger itself, of validators on the UNL
that the network has stopped counting for the time being because they were not
validating. It exists so that ledgers keep being validated when some UNL validators are
offline. A validator on the list is still on the UNL and is not punished in any other
way, but two things change on every node:

- its validations are thrown away before validations are counted
  [`validations_filtered`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/detail/ValidatorList.cpp#L2180) [`filter_used`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/ledger/detail/LedgerMaster.cpp#L249), and
- it is left out of the number of validators the quorum is worked out from
  [`effective_unl`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/detail/ValidatorList.cpp#L2096) [`quorum_call`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/detail/ValidatorList.cpp#L2109).

The list lives in one ledger object of type `NegativeUNL`. Its index is the first half
of the SHA-512 of the two bytes `00 4E` [`object_index`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/libxrpl/protocol/Indexes.cpp#L235) [`namespace_byte`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/libxrpl/protocol/Indexes.cpp#L83):
`2E8A59AA9D3B5B186B0B9E0F62E6C02587CA74A4D778938E957B6357D364B244`. The object has up
to three fields: `DisabledValidators` (each with a `PublicKey` and the
`FirstLedgerSequence` it was disabled in), `ValidatorToDisable` and
`ValidatorToReEnable` (changes that wait for the next flag ledger).

## 2. How a validator gets on and off the list

Everything happens at **flag ledgers**: ledgers whose sequence is a multiple of 256
[`flag_interval`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/ledger/Ledger.h#L426) [`is_flag_ledger`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/ledger/Ledger.cpp#L972). The ledger just before one is the voting ledger
[`is_voting_ledger`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/ledger/Ledger.cpp#L977). 256 ledgers are about 13 minutes at 3 seconds a ledger; the
checker prints the pace it measured.

1. **Scoring.** When the previous ledger was a voting ledger, each validator prepares
   its vote for the flag ledger [`vote_on_voting_ledger`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/consensus/RCLConsensus.cpp#L379) [`vote_call`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/consensus/RCLConsensus.cpp#L385). It counts, for
   every UNL validator, how many of the last 256 ledgers that validator validated, as
   seen by this node [`score_counts_validations`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NegativeUNLVote.cpp#L210).
2. **Who may vote.** A node only votes if it validated more than 230 of those 256
   ledgers itself. With fewer than 230 it stays out [`min_local_vals`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NegativeUNLVote.h#L69)
   [`local_must_validate`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NegativeUNLVote.cpp#L221), and the next test asks for more than 230
   [`local_vote_needs_more`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NegativeUNLVote.cpp#L231), so exactly 230 does not vote either.
3. **Who can be disabled.** A validator with fewer than 128 of 256 validations
   [`low_water_mark`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NegativeUNLVote.h#L57) [`disable_candidate`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NegativeUNLVote.cpp#L282) that is not already on the list and was not
   added to the UNL within the last 512 ledgers [`disable_not_new`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NegativeUNLVote.cpp#L283)
   [`new_validator_skip`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NegativeUNLVote.h#L74) [`new_validators_noted`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/consensus/RCLConsensus.cpp#L1064) [`new_validator_purge`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NegativeUNLVote.cpp#L346). And only
   while fewer than a quarter of the UNL, rounded up, is listed [`max_listed`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NegativeUNLVote.h#L78)
   [`cap_check`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NegativeUNLVote.cpp#L256) [`cap_compare`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NegativeUNLVote.cpp#L263). A change that is already waiting counts as done
   [`pending_counted`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NegativeUNLVote.cpp#L65).
4. **Who can be re-enabled.** A listed validator with more than 204 of 256 validations
   [`high_water_mark`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NegativeUNLVote.h#L63) [`reenable_candidate`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NegativeUNLVote.cpp#L292). If there is none, a listed validator that
   is no longer on the UNL at all [`reenable_off_unl`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NegativeUNLVote.cpp#L313).
5. **One of each per flag ledger.** At most one validator to disable and one to
   re-enable are proposed [`one_disable_per_flag`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NegativeUNLVote.cpp#L95) [`one_reenable_per_flag`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NegativeUNLVote.cpp#L105). When there
   are several candidates the choice is fixed by the hash of the previous ledger, so
   honest validators pick the same one [`choose_by_hash`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NegativeUNLVote.cpp#L155).
6. **The pseudo-transaction.** The proposal is a `UNLModify` pseudo-transaction. It is
   only accepted in a flag ledger [`tx_only_on_flag`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/tx/detail/Change.cpp#L427), not when a `ValidatorToDisable`
   is already waiting [`tx_one_to_disable`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/tx/detail/Change.cpp#L491) and not for a validator already on the list
   [`tx_not_already_listed`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/tx/detail/Change.cpp#L510). Like any transaction it only gets into the ledger when
   enough validators proposed the same one. It does not change the list yet: it writes
   `ValidatorToDisable` or `ValidatorToReEnable` into the object [`tx_sets_to_disable`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/tx/detail/Change.cpp#L514).
7. **It takes effect one flag ledger later.** When the next flag ledger is built
   [`apply_on_flag`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/ledger/detail/BuildLedger.cpp#L50), the waiting validator is moved into `DisabledValidators` with that
   ledger as its `FirstLedgerSequence` [`apply_first_seq`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/ledger/Ledger.cpp#L805), and a validator waiting for
   re-enabling is removed [`apply_reenable`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/ledger/Ledger.cpp#L794).

What this means in time, at about 13 minutes per 256 ledgers:

| Event | Earliest |
| --- | --- |
| A validator stops validating | it must miss more than half of one 256-ledger window (129 or more ledgers) |
| `ValidatorToDisable` appears | at the flag ledger that ends that window |
| It is on the list and no longer counted | one flag ledger (256 ledgers) later |
| It validates again | it needs more than 204 of 256 in one full window |
| `ValidatorToReEnable` appears | at the flag ledger that ends that window |
| It is counted again | one flag ledger later |

So a validator that comes back is counted again after two to three flag ledgers, about
half an hour. Nothing an operator sends to the network can shorten this.

## 3. What it does to quorum on Post Fiat

Each node keeps a working copy of the list, refreshed from the previous ledger at the
start of every consensus round [`node_copy_set`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L2083). The `validators` admin call shows it
as `NegativeUNL`; the field is absent when the list is empty [`rpc_field`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/detail/ValidatorList.cpp#L1765).

The quorum is

    max( ceil(counting x 0.67), ceil(UNL size x 0.6) )

where "counting" is the UNL without the listed validators [`quorum_rule`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/detail/ValidatorList.cpp#L1934). Post Fiat
uses 0.67 here; the 0.6 part is a floor that listed validators cannot push the quorum
under. The arithmetic is done in 32-bit floating point, which matters for a UNL of 25:
`25 x 0.6f` comes out a hair above 15, so the floor is 16 and not 15. The checker
reproduces this arithmetic; [`fixtures/quorum_table.txt`](fixtures/quorum_table.txt) is
the output of the same expression compiled as C++
([`fixtures/quorum_table.cpp`](fixtures/quorum_table.cpp)) for every UNL size up to 60,
and the self-test compares all 1,890 rows.

For a UNL of 25 (`python3 nunl.py table 25`):

| Listed | Counting | Quorum | Can still drop out |
| --- | --- | --- | --- |
| 0 | 25 | 17 | 8 |
| 1 | 24 | 17 | 7 |
| 2 | 23 | 16 | 7 |
| 3 | 22 | 16 | 6 |
| 4 | 21 | 16 | 5 |
| 5 | 20 | 16 | 4 |
| 6 | 19 | 16 | 3 |
| 7 (the cap) | 18 | 16 | 2 |

Read the last column as: how many more counting validators can stop before ledgers stop
being validated. With one validator listed the quorum is still 17, so the list has not
yet made anything easier; it has only taken one validator out of the count.

Two special cases the checker also reports: a quorum given on the command line replaces
the rule [`quorum_override`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/detail/ValidatorList.cpp#L1856), and when too many validator lists are unavailable the node
sets a quorum that cannot be reached [`quorum_lists_unavailable`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/detail/ValidatorList.cpp#L1894) [`quorum_unreachable`](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/detail/ValidatorList.cpp#L1895).

## 4. How to check

On the validator host, read-only:

    bash run_live.sh              # container name as first argument if it is not postfiatd

or by hand: save the replies of `validators`, `server_info`, `ledger_entry` for the index
above and `ledger` for a few sequences, then

    python3 nunl.py extract --validators v.json --server-info s.json --nunl n.json --header h1.json --header h2.json > bundle.json
    python3 nunl.py check bundle.json

`extract` replaces every validator key by a short id (`k_` and 12 hex digits of the
SHA-256 of the key), so the bundle and the report can be shared. To find your own id,
run `extract` on your own replies: the `own` field is your validator.

| Line | OK | WARN | FAIL |
| --- | --- | --- | --- |
| `node_copy` | `validators` and the ledger object agree | they differ (normal for one ledger around a flag ledger; read again) | |
| `disabled` | list is empty | one or more validators are listed (who, since which ledger, how long) | |
| `pending` | nothing waiting, or only a re-enable | a validator will be disabled at the next flag ledger | |
| `cap` | fewer than a quarter of the UNL listed | the cap is reached | |
| `quorum` | the node reports what the rule gives | the node reports something else, or two calls disagree | quorum cannot be reached |
| `own_key` | not listed, not waiting | listed, re-enable waiting | listed, or about to be |
| `input` | bundle is well formed | | bundle is malformed or unreadable |

Exit code 0 for OK, 1 for WARN, 2 for FAIL.

## 5. What to do

**Your own key is listed (`own_key` FAIL).** Your validations are not being counted and
your agreement score has already fallen: getting listed takes more than half a window of
missed validations. Find out why the node is not validating (stopped, not synced, no
peers, clock, amendment blocked; the [`triage`](../triage/) guide starts from the
symptom) and fix that. Then wait: the list clears itself once the node has validated
more than 204 of 256 ledgers in a window. Run the checker again after each flag ledger;
`own_key` goes to WARN when the re-enable is waiting and to OK one flag ledger later.

**Your own key is about to be listed.** The change is already in the ledger and will
apply at the flag ledger the checker names. It cannot be stopped. Get the node
validating again so that the re-enable follows as soon as possible.

**Another validator is listed (`disabled` WARN).** Nothing to do on your node. Look at
"can still drop out" in the `quorum` line before planning your own maintenance: every
listed validator is one fewer that can be away. If you know the operator, tell them;
they may not have noticed.

**The cap is reached.** No further validator can be taken out of the count, so every
further outage comes straight off the margin. Postpone maintenance.

**`quorum` WARN.** Read again after the next ledger. If the node keeps reporting a
quorum other than the rule's, look for a `--quorum` option in the way the node is
started and compare the build version with the tag above.

**`quorum` FAIL.** With unavailable validator lists, look at `validator_list_sites` and
the [`unl-domain-audit`](../unl-domain-audit/) tool. With a quorum above the number of
counting validators, the network cannot validate until validators return.

**Do not**

- start the node with a `--quorum` override to get ledgers validated,
- remove the listed validator from your own UNL or validator list to "clean up",
- rotate or re-issue validator keys or tokens (the list is by master key and a new
  signing key changes nothing),
- restart the node again and again while it is catching up: every restart costs
  validations in the current window.

**Planned maintenance.** A validator becomes a candidate with fewer than 128 validations
in the 256 ledgers before a flag ledger. An outage of at most 128 ledgers (about six
minutes) can therefore never put it on the list, wherever it falls. A new validator is
also not proposed for disabling during its first 512 ledgers on the UNL.

## 6. Limits

- The rules were read from the source at the tag above; a later version may differ.
  `nunl.py refs --fetch` shows whether the cited lines still say the same.
- Scores are counted by each validator from the validations it saw itself. They are
  not published, so the checker cannot say how close a validator is to being listed or
  re-enabled; it reports what is in the ledger and what the node reports.
- "How long" is measured from ledger close times when the node still holds the ledger
  the validator was disabled in. A node with a short history does not, and the checker
  then estimates from the pace of the ledgers it could read and marks the figure
  `estimated`.
- The checker reads one node. Another node can have a different UNL and so a different
  quorum.
