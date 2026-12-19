# Alert catalogue for Post Fiat validator operators

Generated from `rules.json` by `python3 alertcat.py render`. Do not edit by hand: `render --check` fails when this file and `rules.json` differ.

21 alert conditions. Each one is evaluated by `alertcat.py eval` on a snapshot taken by `alertcat.py collect`; every threshold can be changed, or the rule switched off, in a config file (see README).

A rule whose source is missing from the snapshot is reported **UNKNOWN**, never OK.

| Alert | Severity | Fires when |
| --- | --- | --- |
| [`not_proposing`](#not_proposing) | critical | `server_state is not one of ["proposing"]` |
| [`recent_state_change`](#recent_state_change) | warning | `state_duration_s is below 900 seconds` |
| [`recent_restart`](#recent_restart) | info | `uptime_s is below 3600 seconds` |
| [`no_validated_ledger`](#no_validated_ledger) | critical | `has_validated_ledger is false` |
| [`ledger_stale`](#ledger_stale) | critical | `validated_age_s is above 20 seconds` |
| [`ledger_gap`](#ledger_gap) | warning | `ledger_ranges is not 1 ranges` |
| [`low_peers`](#low_peers) | warning | `peers is below 5 peers` |
| [`amendment_blocked`](#amendment_blocked) | critical | `amendment_blocked is true` |
| [`unsupported_amendment_majority`](#unsupported_amendment_majority) | critical | `unsupported_majority is above 0 amendments` |
| [`unl_expiry`](#unl_expiry) | warning | `unl_days_left is below 14 days` |
| [`unl_not_active`](#unl_not_active) | critical | `unl_status is not "active"` |
| [`quorum_unreachable`](#quorum_unreachable) | critical | `quorum_excess is above 0 validators` |
| [`thin_quorum_margin`](#thin_quorum_margin) | warning | `quorum_margin is below 3 validators` |
| [`slow_consensus`](#slow_consensus) | warning | `converge_time_s is above 6 seconds` |
| [`high_load_factor`](#high_load_factor) | warning | `load_factor is above 10 times the base cost` |
| [`validator_key_unset`](#validator_key_unset) | critical | `validator_key_set is false` |
| [`agreement_1h_low`](#agreement_1h_low) | critical | `agreement_1h_pct is below 90 percent` |
| [`agreement_24h_low`](#agreement_24h_low) | warning | `agreement_24h_pct is below 99 percent` |
| [`disk_low`](#disk_low) | warning | `disk_free_pct is below 15 percent free` |
| [`memory_low`](#memory_low) | warning | `mem_available_pct is below 10 percent available` |
| [`swap_high`](#swap_high) | warning | `swap_used_pct is above 50 percent used` |

## not_proposing

**The node is not proposing** (critical)

- Fires when: `server_state is not one of ["proposing"]`
- Source command: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'`
- Source fields: `result.info.server_state`
- Snapshot fields read: `server_info.server_state`
- Why this threshold: A validator that takes part in consensus reports `proposing`. Any other state (`full`, `tracking`, `syncing`, `connected`, `disconnected`) means it is not sending proposals. For a node that is deliberately not a validator, set the threshold to `["full", "proposing"]`.
- What it means: The validator is not voting. Its agreement score falls for as long as this lasts.

First steps (read-only):

1. Look at the state and how long it has lasted: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'` (fields `server_state`, `server_state_duration_us`, `state_accounting`).
2. Check whether the process came back up recently: `docker inspect -f '{{.State.Status}} {{.State.StartedAt}} restarts={{.RestartCount}}' postfiatd`.
3. Read the last log lines for the reason: `docker logs --tail 200 postfiatd`.
4. A state of `full` on a node meant to validate usually means no validator token is loaded: see `validator_key_unset`. `syncing` or `tracking` just after a start is expected for a few minutes.

## recent_state_change

**The server state changed a short time ago** (warning)

- Fires when: `state_duration_s is below 900 seconds`
- Source command: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'`
- Source fields: `result.info.server_state_duration_us`
- Snapshot fields read: `server_info.server_state_duration_us`
- Why this threshold: A healthy validator stays in one state for days. Fifteen minutes is long enough for a node that has just started to settle and short enough to catch a node that keeps dropping out and coming back.
- What it means: The node left its previous state within the last 15 minutes: it restarted, lost sync, or lost its peers and recovered.

First steps (read-only):

1. See how often each state was entered since the process started: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'` (field `state_accounting.*.transitions`; more than 1 for `full` means it fell out of sync and came back).
2. Check for a process start: `docker inspect -f '{{.State.StartedAt}} restarts={{.RestartCount}}' postfiatd`.
3. Look for the cause around the time of the change: `docker logs --since 30m postfiatd`.

## recent_restart

**The node process started less than an hour ago** (info)

- Fires when: `uptime_s is below 3600 seconds`
- Source command: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'`
- Source fields: `result.info.uptime`
- Snapshot fields read: `server_info.uptime`
- Why this threshold: An hour covers the time a node needs to sync, rebuild its peer list and show a stable state. After that a restart is old news.
- What it means: The process was started within the last hour. Expected after planned maintenance, a warning sign otherwise.

First steps (read-only):

1. Confirm when it started and whether Docker restarted it: `docker inspect -f '{{.State.StartedAt}} restarts={{.RestartCount}} oom={{.State.OOMKilled}}' postfiatd`.
2. If nobody restarted it, look for a host reboot or the kernel killing the process: `uptime` and `journalctl -k --since -2h --no-pager` (search for `Out of memory`).

## no_validated_ledger

**The node has no validated ledger** (critical)

- Fires when: `has_validated_ledger is false`
- Source command: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'`
- Source fields: `result.info.validated_ledger`
- Snapshot fields read: `server_info.validated_ledger`
- Why this threshold: `server_info` shows `validated_ledger` once the node has seen a ledger validated by a quorum of its trusted validators; before that it shows `closed_ledger` instead. There is no number to tune.
- What it means: The node does not know of any ledger the network has validated: it is still starting, cut off from the network, or does not trust enough validators.

First steps (read-only):

1. Check the state and the peer count: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'` (fields `server_state`, `peers`, `validation_quorum`).
2. Check that a validator list is loaded: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"validators"}'` (fields `validator_list.status`, `trusted_validator_keys`). See `quorum_unreachable`.

## ledger_stale

**The last validated ledger is old** (critical)

- Fires when: `validated_age_s is above 20 seconds`
- Source command: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'`
- Source fields: `result.info.validated_ledger.age`
- Snapshot fields read: `server_info.validated_ledger.age`
- Why this threshold: Ledgers close every 3 to 5 seconds, so a healthy node shows an age of 0 to 8 seconds. Twenty seconds is about five missed ledgers: more than a slow round, less than a minute of blindness.
- What it means: The node has not seen a new validated ledger for 20 seconds. Either this node is cut off or the whole network has stopped validating.

First steps (read-only):

1. Find out whether it is this node or the network: compare the `validated_ledger.seq` from `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'` with the public RPC, `curl -s https://rpc.testnet.postfiat.org -d '{"method":"ledger_closed"}'`.
2. If only this node is behind, check `peers` and `server_state` in the same `server_info` output, then see `low_peers`.
3. If the public RPC is stuck as well, it is a network event: check `docker exec postfiatd curl -s localhost:5005 -d '{"method":"consensus_info"}'` and the operator channel, and leave the node running.

## ledger_gap

**The stored ledger history has a gap or is empty** (warning)

- Fires when: `ledger_ranges is not 1 ranges`
- Source command: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'`
- Source fields: `result.info.complete_ledgers`
- Snapshot fields read: `server_info.complete_ledgers`
- Why this threshold: A node that has stayed in sync holds one continuous range, such as `9000000-9001000`. A comma means a hole, and `empty` means no history at all.
- What it means: The node was out of sync at some point and has not back-filled the missing ledgers, or has just started. It can still validate; history queries for the hole fail.

First steps (read-only):

1. Read the ranges: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'` (field `complete_ledgers`).
2. Check when it fell out of sync: `state_accounting` in the same output, and `docker logs --since 6h postfiatd`.
3. A gap usually closes by itself while the node back-fills. Take the snapshot again in an hour before doing anything.

## low_peers

**Few peers** (warning)

- Fires when: `peers is below 5 peers`
- Source command: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'`
- Source fields: `result.info.peers`
- Snapshot fields read: `server_info.peers`
- Why this threshold: A validator needs several independent peers so that one of them failing does not cut it off. Below five, the loss of two or three peers leaves it alone. Raise the threshold on a network where a node normally has many more.
- What it means: The node is connected to fewer than five peers and is at risk of missing proposals and validations.

First steps (read-only):

1. List the peers and their state: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"peers"}'`.
2. Check that the peer port is listening: `ss -ltn`.
3. Check outbound connectivity from the host: `curl -s -o /dev/null -w '%{http_code}\n' https://postfiat.org/testnet_vl.json`.
4. Look for refused or dropped connections: `docker logs --since 30m postfiatd` (search for `Peer` and `Overlay`).

## amendment_blocked

**The node is amendment blocked** (critical)

- Fires when: `amendment_blocked is true`
- Source command: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'`
- Source fields: `result.info.amendment_blocked`
- Snapshot fields read: `server_info.amendment_blocked`
- Why this threshold: The field appears, as `true`, only when the network has enabled an amendment this build does not know. Its absence means not blocked. There is no number to tune.
- What it means: The node no longer understands the network's rules. It stops validating and cannot recover without a newer build.

First steps (read-only):

1. Confirm it: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'` (fields `amendment_blocked`, `build_version`).
2. Find the amendment the build does not support: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"feature"}'` (entries with `"enabled": true` and `"supported": false`).
3. Find out which release supports it (release notes, operator channel) and plan the upgrade. The upgrade is a change to the node: do it as planned maintenance, not as a first step.

## unsupported_amendment_majority

**An amendment this build does not support has a majority** (critical)

- Fires when: `unsupported_majority is above 0 amendments`
- Source command: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"feature"}'`
- Source fields: `result.features.*.supported`, `result.features.*.count`, `result.features.*.threshold`, `result.features.*.enabled`
- Snapshot fields read: `feature.pending`
- Why this threshold: An amendment whose yes votes (`count`) reach `threshold` is enabled after it has held the majority for two weeks. One such amendment that the build does not support is enough: the node will become amendment blocked when it activates.
- What it means: The countdown to `amendment_blocked` is running. There are at most two weeks to upgrade.

First steps (read-only):

1. List the amendments concerned: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"feature"}'` (entries with `"enabled": false`, `"supported": false` and `count` at or above `threshold`).
2. Check the running version against the newest release: `build_version` in `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'`.
3. Plan the upgrade inside the two weeks. Take the snapshot daily until then: if `count` drops below `threshold` the countdown starts again from zero.

## unl_expiry

**The validator list expires soon** (warning)

- Fires when: `unl_days_left is below 14 days`
- Source command: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'`
- Source fields: `result.info.validator_list.expiration`
- Snapshot fields read: `server_info.validator_list.expiration`, `collected_at`
- Why this threshold: When the list expires and no newer one has arrived, the node trusts nobody and stops validating. Two weeks leaves time to find out why no fresh list was fetched; lists are normally re-published long before they expire.
- What it means: The list of trusted validators the node holds is close to its expiry date, so the node is not receiving newer lists or the publisher has not issued one.

First steps (read-only):

1. Read the expiry and sequence of the list: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"validators"}'` (field `publisher_lists[].expiration` and `seq`).
2. Check that the node still fetches the list: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"validator_list_sites"}'` (fields `last_refresh_status`, `last_refresh_time`).
3. Compare with the published list: `curl -s https://postfiat.org/testnet_vl.json`. If the published list has the same expiry, it is the publisher's to renew: report it in the operator channel.

## unl_not_active

**The validator list is not active** (critical)

- Fires when: `unl_status is not "active"`
- Source command: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'`
- Source fields: `result.info.validator_list.status`
- Snapshot fields read: `server_info.validator_list.status`
- Why this threshold: `active` is the only state in which the node uses its list. `expired` and `unknown` both mean it has no usable list.
- What it means: The node has no usable list of trusted validators and cannot validate.

First steps (read-only):

1. Read the status and the lists: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"validators"}'` (fields `validator_list.status`, `publisher_lists[].available`).
2. Check the fetches: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"validator_list_sites"}'` (field `last_refresh_status`; anything other than `accepted` or `same_sequence` is the reason).
3. Check that the host can reach the list site: `curl -s -o /dev/null -w '%{http_code}\n' https://postfiat.org/testnet_vl.json`.

## quorum_unreachable

**The quorum is larger than the number of trusted validators** (critical)

- Fires when: `quorum_excess is above 0 validators`
- Source command: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"validators"}'`
- Source fields: `result.info.validation_quorum (server_info)`, `result.trusted_validator_keys (validators)`
- Snapshot fields read: `server_info.validation_quorum`, `validators.trusted_count`
- Why this threshold: A node with no usable validator list sets its quorum to an impossible value (4294967295), so no ledger can ever count as validated. Any quorum above the number of trusted validators has the same effect.
- What it means: The node cannot validate anything, whatever the rest of the network does. This goes with `unl_not_active` or an empty trusted list.

First steps (read-only):

1. Read both numbers: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"validators"}'` (fields `validation_quorum`, `trusted_validator_keys`).
2. Follow `unl_not_active`: the cause is almost always a list that was not loaded or has expired.

## thin_quorum_margin

**Few proposers above the quorum** (warning)

- Fires when: `quorum_margin is below 3 validators`
- Source command: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'`
- Source fields: `result.info.last_close.proposers`, `result.info.validation_quorum`, `result.info.server_state`
- Snapshot fields read: `server_info.last_close.proposers`, `server_info.validation_quorum`, `server_info.server_state`
- Why this threshold: `proposers` counts the other validators seen in the last round; this node counts as one more when it is proposing. The margin is that total minus the quorum. Below three, the loss of three more validators stops the network. On a small network, lower the threshold.
- What it means: The network is close to losing its quorum, or this node hears too few of the other validators.

First steps (read-only):

1. Compare over a few rounds: run `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'` three times, ten seconds apart (fields `last_close.proposers`, `validation_quorum`).
2. See which validators the node hears: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"consensus_info"}'` (field `peer_positions`).
3. If `peers` is low as well, it is this node's view: see `low_peers`. Otherwise it is a network condition: report it in the operator channel.

## slow_consensus

**The last consensus round was slow** (warning)

- Fires when: `converge_time_s is above 6 seconds`
- Source command: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'`
- Source fields: `result.info.last_close.converge_time_s`
- Snapshot fields read: `server_info.last_close.converge_time_s`
- Why this threshold: Rounds normally converge in 2 to 4 seconds. More than 6 seconds in a single snapshot may be one slow round; if it shows in several snapshots in a row, validators disagree or messages arrive late.
- What it means: Consensus is taking longer than usual, either across the network or as seen from this node.

First steps (read-only):

1. Take three more readings ten seconds apart: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'` (field `last_close.converge_time_s`).
2. Look for disputed transactions and late validators: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"consensus_info"}'`.
3. Check the host is not short of CPU or disk: `uptime` and `docker stats --no-stream postfiatd`.

## high_load_factor

**The load factor is raised** (warning)

- Fires when: `load_factor is above 10 times the base cost`
- Source command: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'`
- Source fields: `result.info.load_factor`
- Snapshot fields read: `server_info.load_factor`
- Why this threshold: `load_factor` is 1 on an idle node and multiplies the transaction cost when the node or the network is busy. Short rises to 2 or 3 are normal under traffic; above 10 the node is asking ten times the normal cost.
- What it means: The node is overloaded itself (the `load_factor_local` part) or the network's open ledger is full (the `load_factor_fee_escalation` part).

First steps (read-only):

1. See which part is raised: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'` (field `load_factor`; `load_factor_local`, `load_factor_net` and `load_factor_fee_escalation` are shown when raised; `load.job_types` shows waiting jobs).
2. Check the transaction queue: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"fee"}'`.
3. If it is local load, check the host: `uptime`, `free -m` and `docker stats --no-stream postfiatd`.

## validator_key_unset

**No validator key is loaded** (critical)

- Fires when: `validator_key_set is false`
- Source command: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'`
- Source fields: `result.info.pubkey_validator`
- Snapshot fields read: `server_info.pubkey_validator_set`
- Why this threshold: `pubkey_validator` is the text `none` on a node running without a validator token. The snapshot stores only whether a key is set, never the key.
- What it means: The node runs as an ordinary server and does not validate. Expected for a stock node; on a validator it means the token was not read at start.

First steps (read-only):

1. Confirm it: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'` (field `pubkey_validator`) and `docker exec postfiatd curl -s localhost:5005 -d '{"method":"validator_info"}'` (an error here means no validator key).
2. Check the start-up log for the reason: `docker logs postfiatd 2>&1 | head -n 100`.
3. Fixing it means changing the node's configuration: plan it, do not improvise. Switch this rule off in the config for a node that is not meant to validate.

## agreement_1h_low

**Agreement over the last hour is low** (critical)

- Fires when: `agreement_1h_pct is below 90 percent`
- Source command: `curl -s https://vhs.testnet.postfiat.org/v1/network/validator/YOUR_MASTER_PUBLIC_KEY`
- Source fields: `agreement_1h.missed`, `agreement_1h.total`
- Snapshot fields read: `agreement.1h.missed`, `agreement.1h.total`
- Why this threshold: The validator history service counts, per validator, the validated ledgers it signed and the ones it missed. One hour is about 1,200 ledgers; missing more than one in ten of them is an outage in progress, not noise.
- What it means: The validator has missed more than 10% of the last hour's ledgers as seen by the network.

First steps (read-only):

1. Check the node now: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'` (fields `server_state`, `validated_ledger.age`, `peers`).
2. Read the figures yourself: `curl -s https://vhs.testnet.postfiat.org/v1/network/validator/YOUR_MASTER_PUBLIC_KEY` (fields `agreement_1h`, `agreement_24h`).
3. If the node looks healthy but the score is low, check the clock: `timedatectl`. A wrong clock makes validations arrive too late to count.

## agreement_24h_low

**Agreement over the last 24 hours is low** (warning)

- Fires when: `agreement_24h_pct is below 99 percent`
- Source command: `curl -s https://vhs.testnet.postfiat.org/v1/network/validator/YOUR_MASTER_PUBLIC_KEY`
- Source fields: `agreement_24h.missed`, `agreement_24h.total`
- Snapshot fields read: `agreement.24h.missed`, `agreement.24h.total`
- Why this threshold: A day is about 28,500 ledgers, so 99% allows roughly 285 missed ledgers, or about 15 minutes. A healthy validator sits above 99.9%; a short planned restart costs under 0.1%.
- What it means: The validator missed more than 1% of the last day's ledgers. Scores like this, repeated, put a place on the trusted list at risk.

First steps (read-only):

1. Read the figures and the daily reports: `curl -s https://vhs.testnet.postfiat.org/v1/network/validator/YOUR_MASTER_PUBLIC_KEY` and the same address with `/reports` added.
2. Line the misses up with restarts and state changes: `docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}'` (field `state_accounting`) and `docker inspect -f '{{.State.StartedAt}} restarts={{.RestartCount}}' postfiatd`.
3. Look for errors in that period: `docker logs --since 24h postfiatd 2>&1 | grep -c -e ERR -e FTL`.

## disk_low

**Little free disk space** (warning)

- Fires when: `disk_free_pct is below 15 percent free`
- Source command: `df -h /`
- Source fields: `statvfs: f_bavail, f_blocks, f_frsize`
- Snapshot fields read: `host.disk.free_bytes`, `host.disk.total_bytes`
- Why this threshold: The node stops when it cannot write its databases. At 15% free there is time to act; the right figure depends on disk size and on how much history the node keeps (`online_delete`), so set it per host.
- What it means: The file system that holds the node's data is close to full.

First steps (read-only):

1. See which file system is filling: `df -h`.
2. See what takes the space: `docker system df` and `du -xh --max-depth=2 /var/lib/docker | sort -h | tail -n 15` (needs root to read).
3. Check the container's log size: `docker inspect -f '{{.LogPath}}' postfiatd`, then `du -h` on that path.

## memory_low

**Little memory available** (warning)

- Fires when: `mem_available_pct is below 10 percent available`
- Source command: `grep -e MemTotal -e MemAvailable /proc/meminfo`
- Source fields: `MemAvailable`, `MemTotal`
- Snapshot fields read: `host.mem.MemAvailable_kB`, `host.mem.MemTotal_kB`
- Why this threshold: `MemAvailable` is the kernel's estimate of what can be given to programs without swapping. Under 10% the host is one burst away from swapping heavily or from the kernel killing the largest process, which is the node.
- What it means: The host is short of memory: the node will slow down as it is pushed into swap, or be killed if there is none left.

First steps (read-only):

1. See the totals: `free -m`.
2. See what uses it: `docker stats --no-stream postfiatd` and `ps -eo pid,rss,comm --sort=-rss | head -n 8`.
3. Check whether the kernel has already killed something: `journalctl -k --since -24h --no-pager` (search for `Out of memory`).

## swap_high

**More than half of the swap space is in use** (warning)

- Fires when: `swap_used_pct is above 50 percent used`
- Source command: `grep -e SwapTotal -e SwapFree /proc/meminfo`
- Source fields: `SwapTotal`, `SwapFree`
- Snapshot fields read: `host.mem.SwapTotal_kB`, `host.mem.SwapFree_kB`
- Why this threshold: Swap is the reserve behind `memory_low`. Half used means the reserve is going and the node's pages are being read back from disk, which slows consensus. A host with no swap reports 0 and never fires.
- What it means: The host has been short of memory for a while and the reserve is half gone.

First steps (read-only):

1. See the totals and the devices: `free -m` and `swapon --show`.
2. See how much of the node itself is swapped out: `grep VmSwap /proc/$(docker inspect -f '{{.State.Pid}}' postfiatd)/status`.
3. Check whether swapping is active right now (the `si` and `so` columns): `vmstat 5 3`.
