# Admin RPC field reference for validator operators

Read-only calls a Post Fiat validator operator uses day to day, the response fields that matter,
what a healthy value looks like and what to do when it is off. Written against `postfiatd` 1.0.9
(rippled family) on the Post Fiat testnet.

Every table row below is checked by `rpc_doctest.py`: the field path must exist in the response
and have the JSON type named in the second column. See `README.md` for how to run the check.

## How to read this

Send a call to the admin port from the validator host. With the node in Docker:

    echo '{"method": "server_info", "params": [{}]}' | sudo docker exec -i postfiatd curl -s localhost:5005 -d @-

None of the calls here changes anything on the node. Calls that do (`stop`, `connect`,
`ledger_accept`, `log_level` with a level, `feature` with a `vetoed` parameter, `sign`, `submit`
and others) are left out on purpose, and the checker refuses to send them.

Path notation: `result.info.peers` is a key inside a key. `[]` means "every element of this
array". `*` means "every key of this object" where the keys differ from node to node (hashes,
public keys). Types are JSON types. `number` accepts a whole number or a fraction; `integer`
accepts only a whole number. `optional` means the field is not always in the response; the last
column says when it appears.

Several counters are **strings holding a number** (for example `server_state_duration_us`,
`peer_disconnects`, everything in `fee`). Convert before comparing. Times in `server_state` and
`ledger` are seconds since 2000-01-01 UTC; add 946684800 for a Unix time.

Before sharing any response: `hostid`, `pubkey_node`, `pubkey_validator`, peer `address` and
`public_key`, and everything in `validator_info` identify your host. `rpc_doctest.py` replaces
them when it saves samples.

## server_info

The first call for any question. One human-readable summary: state, peers, last validated ledger,
last consensus round, quorum and validator list.

Request: `{"method": "server_info", "params": [{}]}`
Sample: `samples/server_info.json`

| Field path | Type | Healthy | If it is off |
| --- | --- | --- | --- |
| `result.status` | string | `success` | An `error` field says why; `noPermission` means you are not on the admin port. |
| `result.info.build_version` | string | The version most of the network runs | Behind: plan an upgrade in a maintenance window. Ahead of everyone: check you meant to. |
| `result.info.server_state` | string | `proposing` on a validator | `full`: in sync but not proposing (just started, or no validator token loaded). `connected`, `syncing`, `tracking`: catching up, wait and watch `complete_ledgers`. `disconnected`: no peers, check network and the peer port. |
| `result.info.server_state_duration_us` | string | Large and growing (microseconds in the current state) | A small value means the state changed recently; look at `state_accounting` and the log around that time. |
| `result.info.state_accounting.*.transitions` | string | `full` and `proposing` counts stay flat after start-up | A count that keeps rising means the node keeps falling out of sync: check peers, CPU steal, disk latency. |
| `result.info.state_accounting.*.duration_us` | string | Almost all time in `full` (which includes proposing) | Time building up in `connected`, `syncing` or `tracking` is time not validating. |
| `result.info.complete_ledgers` | string | One range ending at the validated ledger, such as `1000-2000` | `empty` right after start is normal. Several ranges mean a gap in history; a validator still validates, but history queries for the gap fail. |
| `result.info.peers` | integer | 10 or more | Under 5: check the peer port is reachable from outside, and the `peers` call for who is left. 0: the node is isolated. |
| `result.info.validated_ledger.seq` | integer, optional | Rises by one every few seconds. Absent until the node has a validated ledger | Not rising: the node has lost the network. Compare with a public endpoint. |
| `result.info.validated_ledger.age` | integer, optional | Under 10 (seconds) | Over 20: not keeping up. Check `server_state`, peers and `io_latency_ms`. |
| `result.info.validated_ledger.hash` | string, optional | Same hash as other nodes report for that `seq` | Different hash for the same `seq` means the node is on a fork: stop relying on it and compare with public endpoints. |
| `result.info.validated_ledger.base_fee_xrp` | number, optional | The network's base fee in whole units (a small fraction) | Differs from other nodes: compare `fee` and the fee settings in the ledger. |
| `result.info.validated_ledger.reserve_base_xrp` | number, optional | Same as other nodes | As above. |
| `result.info.validated_ledger.reserve_inc_xrp` | number, optional | Same as other nodes | As above. |
| `result.info.closed_ledger` | object, optional | Absent. It replaces `validated_ledger` while the node has no validated ledger | Present for more than a few minutes after start: the node is not reaching the network's validated chain. |
| `result.info.last_close.proposers` | integer | Close to the number of validators on the UNL, and at least `validation_quorum` | Below quorum: the network (or your view of it) cannot validate. Check peers first, then whether others see the same. |
| `result.info.last_close.converge_time_s` | number | 2 to 4 (seconds). A whole number of seconds is sent without a fraction | Above 6 for many rounds: slow consensus, usually network-wide load or validators dropping out. |
| `result.info.validation_quorum` | integer | 80 % of the UNL size, rounded up | 4294967295 means the node has no usable validator list and cannot validate: check `validators` and `validator_list_sites`. |
| `result.info.validator_list.status` | string | `active` | `expired` or `unknown`: the node could not refresh the list, see `validator_list_sites`. |
| `result.info.validator_list.count` | integer | 1 or more published lists | 0: no list loaded; check the validators file and list sites. |
| `result.info.validator_list.expiration` | string | A date well in the future | Within days: check that list sites refresh; an expired list stops validation. |
| `result.info.load_factor` | number | 1 | Above 1: the node is charging more because it or the network is busy. See the `load_factor_*` fields in `server_state`. |
| `result.info.io_latency_ms` | integer | 1 | Sustained above 10: the node's main loop is slow. Look at disk latency and CPU steal on the host. |
| `result.info.jq_trans_overflow` | string | `0` | Rising: the job queue is dropping transactions under load. |
| `result.info.peer_disconnects` | string | Rises slowly | A fast rise means peers are churning: check the network and the peer list. |
| `result.info.peer_disconnects_resources` | string | `0` or rising very slowly | Rising: this node drops peers for using too many resources, or is overloaded itself. |
| `result.info.load.threads` | integer | Set from `node_size` and the CPU count | Informational. |
| `result.info.load.job_types` | array, optional | Short list of job types busy right now. Absent when nothing is queued | Entries with large `waiting` or `avg_time` point at what is slow. |
| `result.info.uptime` | integer | Seconds since the process started | A small value you did not expect means the node restarted: check the container's restart count and the log. |
| `result.info.initial_sync_duration_us` | string | Microseconds the node took to reach `full` after this start | Useful when planning restarts: this is the least downtime a restart costs. |
| `result.info.time` | string | Current UTC time | More than a second or two from real time: check the host's time sync. |
| `result.info.network_id` | integer | The network's id (2025 on the Post Fiat testnet) | A different id means the node is configured for another network. |
| `result.info.node_size` | string | The size set in the config (`tiny` to `huge`) | Informational; it sets cache sizes and thread counts. |
| `result.info.git.hash` | string | The commit the binary was built from | Use it to tell two builds with the same version apart. |
| `result.info.pubkey_validator` | string | Your validator's public key | `none`: the node has no validator token and will never propose. |
| `result.info.pubkey_node` | string | The node's peer identity key | Changes if the node database is recreated; peers and monitoring keyed on it need updating. |
| `result.info.hostid` | string | The host name (admin connections only) | Remove before sharing output. |
| `result.info.ports[].port` | string | The ports from the config | A port missing here is not being served. |
| `result.info.ports[].protocol[]` | string | `peer`, `http`, `ws2` and so on per port | Admin protocols must not be on a publicly reachable port. |
| `result.info.amendment_blocked` | boolean, optional | Absent. Appears (as `true`) only when blocked | The network enabled an amendment this build does not know. The node cannot validate until it is upgraded. |

## server_state

The same summary in machine units: fees in drops, load as a ratio, times as numbers. Use it in
scripts and alerts.

Request: `{"method": "server_state", "params": [{}]}`
Sample: `samples/server_state.json`

| Field path | Type | Healthy | If it is off |
| --- | --- | --- | --- |
| `result.status` | string | `success` | As in `server_info`. |
| `result.state.server_state` | string | `proposing` | As in `server_info`. |
| `result.state.build_version` | string | As in `server_info` | As in `server_info`. |
| `result.state.complete_ledgers` | string | As in `server_info` | As in `server_info`. |
| `result.state.peers` | integer | 10 or more | As in `server_info`. |
| `result.state.load_base` | integer | 256 | It is the unit: load is `load_factor / load_base`. |
| `result.state.load_factor` | integer | Equal to `load_base` | Higher: fees are being raised. The four fields below say which part is raising them. |
| `result.state.load_factor_server` | integer | Equal to `load_base` | Higher: this server itself is loaded (CPU, disk, job queue). |
| `result.state.load_factor_fee_escalation` | integer | Equal to `load_factor_fee_reference` | Higher: the open ledger is over its expected size; network-wide traffic, not a fault of this node. |
| `result.state.load_factor_fee_queue` | integer | Equal to `load_factor_fee_reference` | Higher: the transaction queue is full enough to raise its entry fee. |
| `result.state.load_factor_fee_reference` | integer | 256 | The unit for the two fee fields above. |
| `result.state.validated_ledger.seq` | integer, optional | As in `server_info` | As in `server_info`. |
| `result.state.validated_ledger.hash` | string, optional | As in `server_info` | As in `server_info`. |
| `result.state.validated_ledger.close_time` | integer, optional | Within a few seconds of now (seconds since 2000-01-01 UTC) | Old: the node is behind. |
| `result.state.validated_ledger.base_fee` | integer, optional | The network's base fee in drops | Differs from other nodes: compare the fee settings in the ledger. |
| `result.state.validated_ledger.reserve_base` | integer, optional | The network's account reserve in drops | As above. |
| `result.state.validated_ledger.reserve_inc` | integer, optional | The network's owner reserve in drops | As above. |
| `result.state.last_close.converge_time` | integer | 2000 to 4000 (milliseconds) | As `converge_time_s` in `server_info`. |
| `result.state.last_close.proposers` | integer | As in `server_info` | As in `server_info`. |
| `result.state.validation_quorum` | integer | As in `server_info` | As in `server_info`. |
| `result.state.validator_list_expires` | integer | Far in the future (seconds since 2000-01-01 UTC) | 0 or in the past: no usable list. See `validator_list_sites`. |
| `result.state.io_latency_ms` | integer | 1 | As in `server_info`. |
| `result.state.uptime` | integer | As in `server_info` | As in `server_info`. |
| `result.state.server_state_duration_us` | string | As in `server_info` | As in `server_info`. |
| `result.state.jq_trans_overflow` | string | `0` | As in `server_info`. |
| `result.state.network_id` | integer | As in `server_info` | As in `server_info`. |

## peers

Who the node is connected to. Use it when the peer count drops, or to see which versions and
ledgers your peers are on.

Request: `{"method": "peers", "params": [{}]}`
Sample: `samples/peers.json`

| Field path | Type | Healthy | If it is off |
| --- | --- | --- | --- |
| `result.status` | string | `success` | As in `server_info`. |
| `result.peers` | array | 10 or more entries, a mix of inbound and outbound | Only outbound peers: the peer port is probably not reachable from outside. |
| `result.peers[].address` | string | IP and port of the peer | Remove before sharing output. |
| `result.peers[].public_key` | string | The peer's node key | Use it, not the address, to recognise a peer over time. |
| `result.peers[].version` | string | Mostly the current release | Many peers on a newer version than yours: an upgrade is out. |
| `result.peers[].uptime` | integer | Hours or more for most peers (seconds connected) | All small: your node restarted or lost its network recently. |
| `result.peers[].latency` | integer | Under 300 (milliseconds) | High for every peer: the problem is on your side. High for one: ignore it. |
| `result.peers[].complete_ledgers` | string, optional | A range ending near the current ledger. Absent until the peer has reported one | Peers far behind cannot help your node sync. |
| `result.peers[].ledger` | string, optional | The hash of the peer's last closed ledger; most peers agree | Your node disagreeing with most peers is the thing to worry about, not one odd peer. |
| `result.peers[].load` | integer | Low and steady | A high value is what this node charges the peer for resource use; it drops peers that go too high. |
| `result.peers[].inbound` | boolean, optional | Present (as `true`) on peers that connected to you | No peer has it: nobody can reach your peer port. |
| `result.peers[].protocol` | string | The same protocol version for all peers | Informational. |
| `result.peers[].metrics.avg_bps_recv` | string | Steady | One peer far above the rest is sending you most of your traffic. |
| `result.peers[].metrics.avg_bps_sent` | string | Steady | As above, for what you send. |
| `result.peers[].metrics.total_bytes_recv` | string | Grows with uptime | Informational. |
| `result.peers[].metrics.total_bytes_sent` | string | Grows with uptime | Informational. |
| `result.peers[].track` | string, optional | Absent for a peer in step with you. `diverged` or `unknown` otherwise | Most peers `diverged`: your node is the one off the network's chain. |
| `result.peers[].sanity` | string, optional | Older name for `track`, sent alongside it | As `track`. |
| `result.peers[].status` | string, optional | The peer's last reported status, when it sent one | Informational. |
| `result.peers[].network_id` | string, optional | Your network's id, when the peer sent one | A different id: the peer is on another network and will be dropped. |
| `result.peers[].server_domain` | string, optional | The domain the peer announces, when it has one | Informational. |
| `result.cluster` | object | Empty unless you run a cluster | Informational. |

## validators

The validator lists the node trusts and the quorum it derived from them. Use it when
`validation_quorum` looks wrong or after a list change.

Request: `{"method": "validators", "params": [{}]}`
Sample: `samples/validators.json`

| Field path | Type | Healthy | If it is off |
| --- | --- | --- | --- |
| `result.status` | string | `success` | As in `server_info`. |
| `result.validation_quorum` | integer | 80 % of the trusted keys, rounded up | 4294967295: no usable list. |
| `result.validator_list.status` | string | `active` | As in `server_info`. |
| `result.validator_list.count` | integer | 1 or more | As in `server_info`. |
| `result.validator_list.expiration` | string | Well in the future | As in `server_info`. |
| `result.validator_list.validator_list_threshold` | integer | 1 with a single publisher | With several publishers, a validator must be on this many lists to be trusted. |
| `result.publisher_lists[].available` | boolean | `true` | `false`: the list from this publisher could not be loaded or verified. |
| `result.publisher_lists[].uri` | string | The publisher's list address | A wrong address here comes from the config. |
| `result.publisher_lists[].seq` | integer | Rises when the publisher issues a new list | Lower than other operators see: your node has an old list. |
| `result.publisher_lists[].expiration` | string | Well in the future | Close: the publisher must issue a new list. |
| `result.publisher_lists[].effective` | string, optional | When the list took effect, on version 2 lists | Informational. |
| `result.publisher_lists[].version` | integer | 1 or 2 | Informational. |
| `result.publisher_lists[].pubkey_publisher` | string | The publisher key from your config | A different key means a different publisher. |
| `result.publisher_lists[].list[]` | string | The validators' master keys on the list | Your own key missing: you are not on the UNL (this is normal for a new validator). |
| `result.trusted_validator_keys[]` | string | Every key the node counts for quorum | Empty: nothing is trusted, the node cannot validate. |
| `result.signing_keys.*` | string | Master key to current signing key, per validator that published a manifest | A validator missing here has no manifest known to your node. |
| `result.local_static_keys` | array | Empty when you use a published list | Keys here come from a `[validators]` section in the config. |

## validator_list_sites

Where the node downloads validator lists from, and whether the last download worked.

Request: `{"method": "validator_list_sites", "params": [{}]}`
Sample: `samples/validator_list_sites.json`

| Field path | Type | Healthy | If it is off |
| --- | --- | --- | --- |
| `result.status` | string | `success` | As in `server_info`. |
| `result.validator_sites[].uri` | string | The list site from the config | Wrong site: fix needs a config change and restart; plan it. |
| `result.validator_sites[].last_refresh_status` | string, optional | `accepted` or `same_sequence`. Absent before the first attempt | `invalid`, `untrusted`, `unsupported_version`, `expired`: the site serves a list the node rejects; tell the publisher. |
| `result.validator_sites[].last_refresh_time` | string, optional | Within the last `refresh_interval_min` minutes | Old: the node cannot reach the site (DNS, TLS, firewall). |
| `result.validator_sites[].next_refresh_time` | string | In the near future | In the past: the refresh timer is stuck; note it and watch the list expiry. |
| `result.validator_sites[].refresh_interval_min` | integer | 5 by default | Informational. |
| `result.validator_sites[].last_refresh_message` | string, optional | Absent. Appears with the error text when a refresh failed | Read it: it names the failure. |

## consensus_info

A snapshot of the consensus round in progress. It changes several times a second, so two calls
rarely look alike; many fields exist only during part of a round.

Request: `{"method": "consensus_info", "params": [{}]}`
Sample: `samples/consensus_info.json`

| Field path | Type | Healthy | If it is off |
| --- | --- | --- | --- |
| `result.status` | string | `success` | As in `server_info`. |
| `result.info.phase` | string | `open`, `establish` or `accepted`, changing every call | Stuck in `establish` across many calls: the round is not converging. |
| `result.info.proposing` | boolean | `true` on a validator | `false`: not proposing; see `server_state`. |
| `result.info.validating` | boolean | `true` on a validator | `false`: no validator token loaded, or the node is not in sync. |
| `result.info.synched` | boolean | `true` | `false`: the node is working on the wrong ledger and is catching up. |
| `result.info.proposers` | integer | Close to the UNL size once the round is under way (0 at the start of a round) | Stays far below quorum through `establish`: validators are missing or unreachable. |
| `result.info.ledger_seq` | integer, optional | The ledger being built, one above the last closed | Absent while the node is on the wrong ledger. |
| `result.info.close_granularity` | integer, optional | 10 (seconds) in steady state | Rising (20, 30...): validators disagree on close times, usually clock trouble somewhere. |
| `result.info.close_resolution` | integer, optional | Same as `close_granularity` | As above. |
| `result.info.previous_proposers` | integer, optional | As `last_close.proposers` in `server_info` | As there. |
| `result.info.previous_mseconds` | integer, optional | 2000 to 4000 | As `converge_time` in `server_state`. |
| `result.info.converge_percent` | integer, optional | Climbs past 100 within a round | Informational. |
| `result.info.current_ms` | integer, optional | Milliseconds into the current phase | Many seconds in `establish`: slow round. |
| `result.info.have_time_consensus` | boolean, optional | `true` late in `establish` | Informational. |
| `result.info.our_position.propose_seq` | integer, optional | Present while this node has a proposal out | Never present on a validator: it is not proposing. |
| `result.info.our_position.previous_ledger` | string, optional | Same as most `peer_positions` | Different from most peers: this node builds on another ledger. |
| `result.info.our_position.transaction_hash` | string, optional | Converges to the peers' value during a round | Informational. |
| `result.info.our_position.close_time` | string, optional | Near the peers' values | Far from the peers: check the host clock. |
| `result.info.peer_positions.*.propose_seq` | integer, optional | One entry per validator heard from this round | Few entries: few validators reach you. |
| `result.info.peer_positions.*.previous_ledger` | string, optional | The same for nearly all entries | A split here is a network disagreement in progress. |
| `result.info.peer_positions.*.transaction_hash` | string, optional | Converging | Informational. |
| `result.info.peer_positions.*.close_time` | string, optional | Within one `close_resolution` of each other | Informational. |
| `result.info.peer_positions.*.peer_id` | string, optional | The proposing validator's node id | Informational. |
| `result.info.acquired[]` | string, optional | Transaction sets fetched this round | Informational. |
| `result.info.close_times.*` | integer, optional | Votes per proposed close time; one clear winner | Votes spread over several times: clocks disagree. |

## feature

Amendments: which are enabled, which this build supports, and how voting stands. Sent without
parameters only; with a `vetoed` parameter the same call changes this node's vote.

Request: `{"method": "feature", "params": [{}]}`
Sample: `samples/feature.json`

| Field path | Type | Healthy | If it is off |
| --- | --- | --- | --- |
| `result.status` | string | `success` | As in `server_info`. |
| `result.features.*.enabled` | boolean | Matches other nodes | An amendment enabled on the network that this node shows as not enabled: the node is behind or on a fork. |
| `result.features.*.supported` | boolean | `true` for everything enabled or near a majority | `false` for an amendment with a majority: upgrade before it activates or the node becomes amendment blocked. |
| `result.features.*.vetoed` | boolean or string, optional | Shown for amendments not yet enabled: `false` when you vote for it, `true` when you vote against, the text `Obsolete` for retired ones. Absent once an amendment is enabled | Your vote is not what you intended: change it deliberately, it is a config or admin action. |
| `result.features.*.name` | string, optional | The amendment's name. Absent for an amendment this build does not know | An unknown amendment gaining votes means a newer release exists. |
| `result.features.*.count` | integer, optional | Validators voting yes, shown for amendments not yet enabled | At or above `threshold`: activation is two weeks away unless votes drop. |
| `result.features.*.threshold` | integer, optional | Votes needed for a majority | Informational. |
| `result.features.*.validations` | integer, optional | Trusted validations in the last flag ledger | Far below the UNL size: validators were missing at the last vote. |

## fee

The transaction cost right now and how full the open ledger and queue are. All amounts are
strings.

Request: `{"method": "fee", "params": [{}]}`
Sample: `samples/fee.json`

| Field path | Type | Healthy | If it is off |
| --- | --- | --- | --- |
| `result.status` | string | `success` | As in `server_info`. |
| `result.drops.base_fee` | string | The network's base fee in drops | Differs from other nodes: compare the fee settings in the ledger. |
| `result.drops.minimum_fee` | string | Equal to `base_fee` | Higher: the queue is charging more to get in. |
| `result.drops.open_ledger_fee` | string | Equal to `base_fee` | Higher: the open ledger is over its expected size; fees escalate until it clears. |
| `result.drops.median_fee` | string | A fixed multiple of the base fee on a quiet network | Informational. |
| `result.current_ledger_size` | string | Below `expected_ledger_size` | Above: fee escalation is active. |
| `result.expected_ledger_size` | string | Grows slowly on a healthy network | Shrinking: the network had slow rounds and lowered its target. |
| `result.current_queue_size` | string | `0` on a quiet network | Near `max_queue_size`: transactions are being held back or dropped. |
| `result.max_queue_size` | string | 20 times `expected_ledger_size` by default | Informational. |
| `result.levels.reference_level` | string | `256` | The unit for the other levels. |
| `result.levels.minimum_level` | string | Equal to `reference_level` | Higher: queue pressure. |
| `result.levels.open_ledger_level` | string | Equal to `reference_level` | Higher: fee escalation is active. |
| `result.levels.median_level` | string | A fixed multiple of `reference_level` | Informational. |
| `result.ledger_current_index` | integer | One or two above the validated ledger | Far above: the node is closing ledgers the network does not validate. |

## ledger (closed)

The header of the node's last closed ledger. Compare it with `ledger (validated)`: on a healthy
node the closed ledger is the validated one or the one right after it.

Request: `{"method": "ledger", "params": [{"ledger_index": "closed"}]}`
Sample: `samples/ledger_closed_header.json`

| Field path | Type | Healthy | If it is off |
| --- | --- | --- | --- |
| `result.status` | string | `success` | `lgrNotFound`: the node has no such ledger yet. |
| `result.ledger_index` | integer | At most a few above the validated index | A growing gap: the node closes ledgers on its own that the network does not validate. |
| `result.ledger_hash` | string | Becomes the validated hash for that index within seconds | Never validated: fork or isolation. |
| `result.validated` | boolean | `true` or `false`; `false` is normal for the newest closed ledger | Informational. |
| `result.ledger.ledger_index` | string | The same index as `result.ledger_index`, as a string | Scripts must convert it. |
| `result.ledger.closed` | boolean | `true` | Informational. |
| `result.ledger.close_time` | integer | Within seconds of now (seconds since 2000-01-01 UTC) | Old: the node is not closing ledgers. |
| `result.ledger.close_time_iso` | string | The same time, readable | Informational. |
| `result.ledger.parent_close_time` | integer | A few seconds before `close_time` | A long gap is a slow round. |
| `result.ledger.close_time_resolution` | integer | 10 | Higher: validators disagreed on close times recently. |
| `result.ledger.close_flags` | integer | 0 | 1: validators did not agree on a close time for this ledger. |
| `result.ledger.parent_hash` | string | The hash of the previous ledger | Informational. |
| `result.ledger.account_hash` | string | Same as other nodes for this index | Different with the same parent: the node computed a different state. Serious; report it. |
| `result.ledger.transaction_hash` | string | Same as other nodes for this index | Informational. |
| `result.ledger.total_coins` | string | Falls slowly as fees are burned | Informational. |

## ledger (validated)

The header of the last ledger the network validated, as this node knows it. The reference point
for comparing with other nodes.

Request: `{"method": "ledger", "params": [{"ledger_index": "validated"}]}`
Sample: `samples/ledger_validated_header.json`

| Field path | Type | Healthy | If it is off |
| --- | --- | --- | --- |
| `result.status` | string | `success` | `lgrNotFound` right after start: no validated ledger yet. |
| `result.validated` | boolean | `true` | `false` should not happen for this request. |
| `result.ledger_index` | integer | Same as `validated_ledger.seq` in `server_info`, within a ledger or two | Behind a public endpoint by more than a few: the node lags. |
| `result.ledger_hash` | string | Same as a public endpoint reports for this index | Different: the node is on a fork. |
| `result.ledger.ledger_index` | string | The same index as a string | Scripts must convert it. |
| `result.ledger.close_time` | integer | Within about 10 seconds of now | Old: the network, or this node's view of it, has stalled. |
| `result.ledger.close_time_iso` | string | The same time, readable | Informational. |
| `result.ledger.account_hash` | string | Same as other nodes | As in `ledger (closed)`. |
| `result.ledger.parent_hash` | string | The previous validated ledger's hash | Informational. |
| `result.ledger.total_coins` | string | Same as other nodes | Informational. |

## ledger_closed

The shortest way to get the last closed ledger's index and hash.

Request: `{"method": "ledger_closed", "params": [{}]}`
Sample: `samples/ledger_closed.json`

| Field path | Type | Healthy | If it is off |
| --- | --- | --- | --- |
| `result.status` | string | `success` | As in `server_info`. |
| `result.ledger_index` | integer | Rises every few seconds | Not rising: the node is not closing ledgers. |
| `result.ledger_hash` | string | Validated shortly after | As in `ledger (closed)`. |

## ledger_current

The index of the open ledger the node is collecting transactions into.

Request: `{"method": "ledger_current", "params": [{}]}`
Sample: `samples/ledger_current.json`

| Field path | Type | Healthy | If it is off |
| --- | --- | --- | --- |
| `result.status` | string | `success` | As in `server_info`. |
| `result.ledger_current_index` | integer | One above the last closed ledger | Far above the validated ledger: see `ledger (closed)`. |

## get_counts

Internal counters: counted objects, SQLite memory, cache sizes and hit rates, node store reads
and writes. Use it for memory questions. (Corrected 2026-12-26: the three `dbKB` fields are
memory figures, not file sizes; see [`counts-growth/NOTE.md`](../counts-growth/NOTE.md).)

Request: `{"method": "get_counts", "params": [{}]}`
Sample: `samples/get_counts.json`

| Field path | Type | Healthy | If it is off |
| --- | --- | --- | --- |
| `result.status` | string | `success` | As in `server_info`. |
| `result.uptime` | string | Readable uptime, such as `5 days, 3 hours` | Informational. |
| `result.dbKBTotal` | integer | A few thousand; kilobytes of memory SQLite has in use in the whole process (`sqlite3_memory_used`), not a file size | Growing over days: SQLite is holding more memory; compare with the process memory trend. |
| `result.dbKBLedger` | integer | Stable; kilobytes of page-cache memory of the ledger database connection, not a file size | As above. |
| `result.dbKBTransaction` | integer | Stable; kilobytes of page-cache memory of the transaction database connection, not a file size | As above. |
| `result.write_load` | integer | 0 | Staying above 0: the node store cannot write as fast as the node produces data; look at disk latency. |
| `result.read_queue` | integer | 0 | Staying above 0: reads are queuing; disk is slow or a peer is asking for a lot of history. |
| `result.read_threads_running` | integer | Below `read_threads_total` | Equal for long: read threads are saturated. |
| `result.read_threads_total` | integer | Set from `node_size` | Informational. |
| `result.node_reads_total` | string | Grows with uptime | Informational; use the difference between two calls. |
| `result.node_reads_hit` | string | Close to `node_reads_total` | A wide gap means many reads for nodes the store does not have (missing history). |
| `result.node_reads_duration_us` | string | Grows slowly | Divide the growth by the growth in reads for the mean read time. |
| `result.node_read_bytes` | string | Grows with uptime | Informational. |
| `result.node_writes` | string | Grows with every ledger | Not growing: the node is not storing ledgers. |
| `result.node_written_bytes` | string | Grows with every ledger | Informational. |
| `result.AL_hit_rate` | number | High (percent) after warm-up | Low for long: caches too small for the load; `node_size` sets them. |
| `result.SLE_hit_rate` | number | Between 0 and 1 | Informational. |
| `result.ledger_hit_rate` | number | High (percent) after warm-up | As `AL_hit_rate`. |
| `result.AL_size` | integer | Stable | Growing without limit over days points at memory growth. |
| `result.treenode_cache_size` | integer | Stable after warm-up | Growing over days: compare with the process memory trend. |
| `result.treenode_track_size` | integer | Stable after warm-up | As above. |
| `result.fullbelow_size` | integer | Stable after warm-up | As above. |
| `result.historical_perminute` | integer | 0 on a node that is not back-filling | Above 0: the node is fetching old ledgers. |
| `result.ripple::Ledger` | integer, optional | Tens of ledgers held in memory. Object counts are listed only above a minimum count | Hundreds and rising: ledgers are not being released; compare with memory growth. |
| `result.ripple::STTx` | integer, optional | Follows traffic | Growing over days with flat traffic points at memory growth. |

## validator_info

This node's validator identity as loaded from its token. Everything in it identifies you. These
are public values, not private keys, but remove them before sharing output.

Request: `{"method": "validator_info", "params": [{}]}`
Sample: `samples/validator_info.json`

| Field path | Type | Healthy | If it is off |
| --- | --- | --- | --- |
| `result.status` | string | `success` | `error` with `notValidator` or similar: the node has no validator configured. |
| `result.master_key` | string | Your validator's master public key, the one on the UNL | A different key: the wrong token is loaded. |
| `result.ephemeral_key` | string, optional | The current signing key from your manifest | Not the key of your latest token: the node runs an old token. |
| `result.seq` | integer, optional | The sequence of your latest manifest | Lower than the manifest the network has: the network ignores this node's validations. |
| `result.manifest` | string, optional | The manifest, base64 | Informational. |
| `result.domain` | string, optional | Your verified domain, when the manifest has one | Missing after you set one: the token was made before the domain was added. |

## Limits of this reference

- Checked on one version (`postfiatd` 1.0.9) and one healthy validator. Fields that appear only
  in trouble (`amendment_blocked`, `closed_ledger`, `last_refresh_message`) are marked optional
  and were not seen; their rows come from how rippled-family servers behave.
- `consensus_info` depends on the moment of the call. A single run confirms only the fields of
  the phase it happened to hit.
- "Healthy" values are for a validator on a quiet testnet. A busy network moves the fee and load
  fields without anything being wrong with your node.
- The checker proves a field exists and has the documented type. It does not prove the meaning
  given here; that part is written from operating experience and the upstream behaviour.
