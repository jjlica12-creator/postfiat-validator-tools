# The exclusion-list fetcher in a postfiatd log: an operator note

What the `ValidatorExclusionManager` lines in `debug.log` mean, what the node does on each
failure, and how to tell from the log that the fetcher is healthy.

Every reference is to the public postfiatd source at tag **v1.0.9**
(commit `32723c15e686a2088f2c83017a6ff909d93822cd`). Short names used below:

| Short name | File |
| --- | --- |
| Fetcher | `src/xrpld/app/misc/RemoteExclusionListFetcher.cpp` |
| Manager | `src/xrpld/app/misc/ValidatorExclusionManager.cpp` |
| ExclMgr | `src/xrpld/app/misc/ExclusionManager.cpp` |
| Config | `src/xrpld/core/detail/Config.cpp` |

The project's own description of the feature is `docs/Exclusions.md` in the same repository
(configuration, list format, signing script, RPC). This note covers what that document does
not: every log line, every failure path and what an operator can check. Where the code and
that document differ, the code at v1.0.9 is what is described here, and the difference is
listed in section 6.

## 1. What the exclusion list is

A validator can vote to exclude accounts. An account is excluded once enough UNL validators
list it: the threshold is the 67 % consensus share of the validators counted, rounded up
(ExclMgr 266-274). A validator's own list comes from two places, merged (Manager 236-246):

- `[validator_exclusions]` in the config file: account addresses typed by the operator;
- `[validator_exclusions_sources]`: remote lists, fetched and signature-checked by the fetcher.

The validator then moves its on-ledger list towards the merged list one change at a time, at
most one add or remove every 10 ledgers (`CHANGE_INTERVAL`, `ValidatorExclusionManager.h` 96;
Manager 97-102 and 118-122).

## 2. Where the source and the interval come from

| Setting | Where it is read | Rule |
| --- | --- | --- |
| `[validator_exclusions_sources]` | Config 1094-1138 | one `url|public_key` per line; the URL must start with `http://` or `https://` (1118-1126), otherwise loading the config throws an error |
| `[validator_exclusions_interval]` | Config 1140-1163 | seconds; below 60 loading the config throws an error (1148-1153) |
| default interval | `src/xrpld/core/Config.h` 219 | 300 seconds |

The example config shipped with the node (`cfg/postfiatd-example.cfg` 1556-1557 and 1572-1573)
sets one source, `https://postfiat.org/exclusions.json`, and an interval of 300.

The manager creates the fetcher only if at least one source is configured, hands it its own
log journal and starts it (Manager 24-32). That journal is named `ValidatorExclusionManager`
(`src/xrpld/app/main/Application.cpp` 1304-1305), which is why fetcher lines appear in the log
as `ValidatorExclusionManager:NFO RemoteExclusionListFetcher: ...`. The separate
`ExclusionManager` class logs under its own partition, `ExclusionManager` (ExclMgr 36).

## 3. One fetch cycle, step by step

1. **Start.** `start()` fetches at once, arms the timer, then logs
   `Started with interval N seconds` (Fetcher 36-60).
2. **Timer.** When the timer fires the node fetches and re-arms the timer for one more interval
   (Fetcher 87-100). If the previous fetch has not finished, the new one is skipped with only a
   debug line, `Already fetching` (Fetcher 105-109).
3. **Request.** One request per source, all started together (Fetcher 118-121). `https`, `http`
   and `file` are handled (188, 207, 224); anything else throws and is logged as
   `Exception starting fetch from` (135-136, 245).
4. **Per-source result.** Exactly one of these per source:
   - `Error fetching from <url>: <reason>` (WRN, 262-263): the connection or the request failed;
   - `Bad HTTP status from <url>: <code>` (WRN, 279-280): any status other than 200 (272);
   - `Error reading from <url>: <reason>` (WRN, 301-302);
   - `Failed to parse or verify from <url>` (ERR, 322-323): the body is not a valid list or the
     signature check failed (310-311);
   - `Successfully fetched and verified from <url>` (NFO, 317-318).
5. **Closing line**, once every source has a result (Fetcher 351-413):
   - every source succeeded: the cached lists are replaced, the combined list is rebuilt and
     `All sources accessible, updating exclusions` is logged (381-389);
   - some succeeded, and this is not the first fetch since start:
     `Only X/Y sources accessible, keeping existing exclusions` (WRN, 390-398). The cached
     lists are **not** replaced; the node keeps the last complete set and stops making
     exclusion changes until a complete fetch succeeds (flag at 397; Manager 63-67 and 224-232);
   - first fetch since start and not every source succeeded:
     `Initial fetch failed - not all sources accessible. No remote exclusions will be used.`
     (ERR, 399-407). The remote lists are emptied (404-405) and no exclusion changes are made
     until a complete fetch succeeds;
   - **no source succeeded, and this is not the first fetch: no closing line at all.** None of
     the three branches applies (381, 390, 399). See section 6.

### Reason lines behind "Failed to parse or verify"

They are written just before the per-source line and do not name the source.

| Line | Level | Where | Meaning |
| --- | --- | --- | --- |
| `Failed to parse JSON` | ERR | Fetcher 423-427 | the body is not JSON |
| `Invalid issuer address` | ERR | 438-447 | `issuer_address` is not an account address |
| `Parse error: <text>` | ERR | 479-482 | exception while reading the list |
| `Skipping invalid address in exclusions` | WRN | 456-465 | one entry is dropped, the rest of the list is still used |
| `Public key mismatch` | ERR | 511-515 | the key inside the file is not the key in the config |
| `Invalid public key format` | ERR | 543-548 | the configured key is not a node public key |
| `Unsupported algorithm: <name>` | ERR | 551-563 | only `ed25519` and `secp256k1` are accepted |
| `Signature verification error: <text>` | ERR | 565-568 | exception during the check |
| `Invalid Ed25519 signature size` | ERR | 585-589 | not 64 bytes of hex |
| `Ed25519 verification error: <text>` | ERR | 594-597 | exception |
| `Failed to decode secp256k1 signature` | ERR | 612-616 | not hex |
| `Secp256k1 verification error: <text>` | ERR | 624-627 | exception |

A well-formed signature that simply does not match (Fetcher 592, 622), a file with no
`signature` object (501-502) and a body that fails the second JSON parse (498-499) write **no
reason line**: only `Failed to parse or verify from <url>` appears.

What is signed: the text `v1:<version>:<timestamp>:<issuer address>:` followed by the excluded
addresses, sorted, one per line (Fetcher 517-540). The `reason` and `date_added` fields are not
covered by the signature.

### Other lines of the partition

| Line | Level | Where | Meaning |
| --- | --- | --- | --- |
| `RemoteExclusionListFetcher: Initialized with N remote sources` | NFO | Fetcher 25-27 | at start |
| `... No remote sources configured` | NFO | 45 | fetcher not started |
| `... Stopped` | NFO | 83 | at shutdown |
| `... Combined exclusions CHANGED, N total addresses from M verified sources` | NFO | 659-661 | the merged remote list differs from the previous one; the manager will queue changes |
| `... Exclusions changed but not all sources accessible, not marking as modified` | WRN | 665-666 | see section 6: not reachable at v1.0.9 |
| `ValidatorExclusionManager: Initialized with N configured exclusions and M remote sources` | NFO | Manager 34-38 | at start |
| `... PF_AccountExclusion feature not enabled` | NFO | 145-150 | the amendment is off; nothing else happens |
| `... Using master key / signing key to derive account: <account>` | NFO | 167-169 | the account whose list this validator manages |
| `... Initialized with current exclusions: N, configured: M` | NFO | 190-192 | on-ledger list size at start |
| `... Remote fetcher not ready yet, no exclusion changes will be made` | NFO | 214-222 | first fetch not finished |
| `... Not all remote sources accessible, no exclusion changes will be made` | WRN | 224-232 | follows a partial or failed first fetch |
| `... Remote exclusion list modified, updating pending changes` | NFO | 70-93 | follows a CHANGED line |
| `... Updated ExclusionManager with N exclusion reasons` | NFO | 295-296 | reasons passed on for the `exclusion_info` RPC |
| `... N pending changes queued` | NFO | 270-271 | adds and removes waiting |
| `... Providing add / remove for <account> at ledger L, N changes remaining` | NFO | 118-122 | one change goes into this validator's next validation |
| `... No validator account set, cannot read from ledger` | WRN | 308 | |
| `... No closed ledger available` | WRN | 316 | |

Lines at debug and trace level (Fetcher 107, 111, 186, 353, 671-673; Manager 49, 59, 65, 99-100,
107, 244-245, 254-255, 265-266, 324, 341-342) appear only if the log level is raised. The parser
knows them too.

## 4. What a healthy log looks like

At the default info level, with S sources and interval T, every T seconds:

- S lines `Successfully fetched and verified from <url>`,
- one line `All sources accessible, updating exclusions`,

and nothing else from this partition unless the list itself changes. With one source and
T = 300 that is 2 lines every 5 minutes, 24 lines an hour.

## 5. What to check

Run these inside the container, or wherever the log is (read-only):

```sh
# 1. result lines in the current log: successes, then anything else from the fetcher
grep -c 'RemoteExclusionListFetcher: Successfully fetched and verified' /var/log/postfiatd/debug.log
grep 'ValidatorExclusionManager:\(WRN\|ERR\)' /var/log/postfiatd/debug.log | tail -n 20

# 2. time of the last complete fetch: should be less than one interval old
grep 'All sources accessible, updating exclusions' /var/log/postfiatd/debug.log | tail -n 1
```

| What you see | What it means | What the node is doing | What to do |
| --- | --- | --- | --- |
| success line and closing line every interval | healthy | using the current list | nothing |
| `Error fetching` / `Bad HTTP status` / `Error reading` for a source | the source is unreachable or answers badly | keeps the last complete list (or none, if it was the first fetch) | check DNS, outbound HTTPS and the URL from the host; wait one interval |
| `Failed to parse or verify`, with or without a reason line | the file is damaged, unsigned, signed by another key or changed in transit | same | compare the `url|public_key` line in the config with the published one; do not remove the key check |
| `Only X/Y sources accessible` | one of several sources failed | keeps the last complete set, makes no exclusion changes | fix or remove the failing source (a config change, so plan it) |
| `Initial fetch failed` | the first fetch after start was not complete | uses no remote exclusions, makes no changes | it retries by itself every interval; no restart is needed |
| no line from the fetcher for more than 1.5 intervals | the fetcher is stopped, a fetch never finished, or every source failed and you are looking only at info-level success lines | unknown from the log alone | look for WRN/ERR lines first; `exclfetch.py` reports this as missed intervals |
| `Combined exclusions CHANGED` then `pending changes queued` and `Providing add/remove` | the published list changed | applying it, one change per 10 ledgers | nothing; the `exclusion_info` RPC shows the result |

`exclfetch.py` in this folder does the counting: cycles, results per source, gaps between
cycles, missed intervals and any line of the partition it does not know.

## 6. Things in the code worth knowing

These are readings of the v1.0.9 source, not behaviour seen on a live node (the log read for
`sample-run/` had no failure of any kind).

1. **When every source fails after the first fetch, there is no closing line and the
   "all sources accessible" flag is not cleared.** `onAllFetchesComplete` has three branches:
   all succeeded (Fetcher 381), some succeeded after the first fetch (390, needs
   `successCount > 0`), and first fetch (399). With one source configured, as in the example
   config, a failed fetch after start-up is always "zero succeeded", so line 397 never runs:
   the only trace is the per-source WRN/ERR line, the node keeps the last good list, and
   `areAllSourcesAccessible()` still answers true (Manager 63 and 224 consult it). In practice
   the list simply stays as it was; a monitor has to count the per-source failure lines, or
   notice that `All sources accessible` stopped appearing. `exclfetch.py` reports such cycles
   as "no closing line".
2. **The warning `Exclusions changed but not all sources accessible, not marking as modified`
   cannot be written at v1.0.9.** `updateCombinedExclusions` is called from one place, Fetcher
   386, two lines after the flag it tests was set to true (384, 654).
3. **Both `ed25519` and `secp256k1` signatures are accepted** (Fetcher 551-558);
   `docs/Exclusions.md` says lists must be signed with Ed25519.
4. **After a partial fetch the cached lists are kept, not updated** (the log text says
   "keeping existing exclusions", Fetcher 390-398); `docs/Exclusions.md` says the system
   "continues with available sources".
5. **A fetch that never completed would block all later ones silently at info level**: the
   `fetching_` guard is cleared only at the end of `onAllFetchesComplete` (412), and a skipped
   fetch writes only a debug line (107). Whether the HTTP client can in fact hang was not
   examined. In the log it would show as silence, which is the reason for the
   missed-interval check.
6. **A wrong but well-formed signature has no reason line** (see section 3).

## 7. Limits of this note

- Written from the source at one tag and one live log of a testnet validator on 1.0.9 with one
  source configured. No failure path was observed live; every failure line above is from the
  source, and the parser is tested against them with a synthetic fixture only.
- The exact wording of `<reason>` in the `Error fetching` and `Error reading` lines comes from
  the network library and is not listed here.
- Line numbers are for tag v1.0.9 and will move in later versions.
