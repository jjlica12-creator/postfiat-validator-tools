# Server states of a Post Fiat validator and how to read state_accounting

Generated from [`states.json`](states.json) by `statecheck.py reference`. Do not edit by hand.
Source links point at `postfiatorg/postfiatd` tag `v1.0.9` (commit `32723c15e686`).

## 1. The short version

`server_info` reports one `server_state`. The node has five modes, from worst to best:
`disconnected` → `connected` → `syncing` → `tracking` → `full`. A validator that is in `full` and takes part in
consensus shows `proposing` instead. `state_accounting` counts, since the process
started, how often the node entered each of the five modes and how long it stayed.

| State | Kind | In one line |
| --- | --- | --- |
| `disconnected` | counted mode | Fewer peers than the node requires. |
| `connected` | counted mode | Has peers, but no validated ledger from the last minute. |
| `syncing` | counted mode | Has a validated ledger from the last minute, not yet in step. |
| `tracking` | counted mode | Agrees with the network; current ledger not confirmed fresh yet. |
| `full` | counted mode | In step with the network. |
| `validating` | label on `full` | Full, signs validations, but does not propose in this round. |
| `proposing` | label on `full` | Full, and taking part in consensus as a proposer. |

## 2. Each state

### `disconnected`

- **Meaning.** The node has fewer peers than its minimum (network_quorum, 1 unless the operator set it). It does not take part in consensus rounds at all until peers return.
- **Entered.** At every start, and later whenever the peer count falls below the minimum.
- **For the operator.** Normal for the first seconds after a start. Later it means the host lost its network or every peer at once: check the network path and the peer port before anything else.
- **Source.** [NetworkOPs.cpp#L1050](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L1050), [NetworkOPs.cpp#L1054](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L1054), [Config.h#L165](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/core/Config.h#L165)

### `connected`

- **Meaning.** The node has enough peers, but the newest validated ledger it knows is at least one minute old (or it has none yet). It is collecting what it needs to follow the network.
- **Entered.** From disconnected when peers are back; from tracking or full when the node finds it is not on the network's ledger; and whenever the node is amendment blocked or its validator list has expired, because both cap the mode at connected.
- **For the operator.** Normal for up to a few minutes after a start. A node that stays here is not receiving validated ledgers: check the validator list (expiry, site reachable), the clock, and whether the node is amendment blocked.
- **Source.** [NetworkOPs.cpp#L1079](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L1079), [NetworkOPs.cpp#L2556](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L2556), [NetworkOPs.cpp#L2560](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L2560), [NetworkOPs.cpp#L1975](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L1975), [NetworkOPs.cpp#L2227](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L2227), [NetworkOPs.cpp#L1843](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L1843), [NetworkOPs.cpp#L1874](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L1874)

### `syncing`

- **Meaning.** Same position as connected, except that the newest validated ledger is less than one minute old. The node sees the network's current ledgers but its own latest closed ledger does not match yet. The node swaps between connected and syncing on this one-minute test alone.
- **Entered.** Whenever the node would be in connected and its newest validated ledger is under one minute old.
- **For the operator.** Normal for seconds after a start or after a brief slip. Minutes in syncing mean the node cannot catch up: look at disk latency, CPU, memory and the node's load factor.
- **Source.** [NetworkOPs.cpp#L2551](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L2551), [NetworkOPs.cpp#L1091](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L1091)

### `tracking`

- **Meaning.** The node believes its ledger chain matches the network's. It is one step from full.
- **Entered.** From connected or syncing at the end of a round, once the node no longer needs a ledger from the network. Also from full, when the node finds it does not hold the ledger before the one it is working on.
- **For the operator.** Usually passes in well under a second on the way to full. A node that sits in tracking is following the network with a delay.
- **Source.** [NetworkOPs.cpp#L2201](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L2201), [NetworkOPs.cpp#L2065](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L2065)

### `full`

- **Meaning.** The node holds the current ledger and that ledger's parent closed recently (within two close-time steps). A node without a validator key stays here. A validator shows this label only when it is neither proposing nor validating.
- **Entered.** From connected or tracking at the end of a round, when the parent of the node's current ledger closed less than two close-time resolution steps ago.
- **For the operator.** The healthy end state for a node that is not a validator. On a validator, a lasting plain "full" means it is not signing: check that the validator token is loaded and that the node is not blocked.
- **Source.** [NetworkOPs.cpp#L2213](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L2213), [NetworkOPs.cpp#L2215](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L2215)

### `validating`

- **Meaning.** Not a separate mode. An admin connection sees this label when the mode is full, the node signs validations, and its consensus mode is not proposing (it is observing, or it has just switched to the right ledger).
- **Entered.** For a round or so after reaching full, and after the node bowed out of a round it was proposing in.
- **For the operator.** Fine for a few rounds. A validator that stays in validating is counted by other nodes as a validator that does not propose: read the consensus lines in the log for the reason.
- **Source.** [NetworkOPs.cpp#L1179](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L1179), [RCLConsensus.cpp#L1026](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/consensus/RCLConsensus.cpp#L1026), [Consensus.h#L1820](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/consensus/Consensus.h#L1820)

### `proposing`

- **Meaning.** Not a separate mode. An admin connection sees this label when the mode is full and the node entered the round as a proposer, which needs a validator key, a node that is not blocked, a validator list that has not expired, and full mode at the start of the round.
- **Entered.** At the start of each round in which those conditions hold.
- **For the operator.** The healthy end state for a validator.
- **Source.** [NetworkOPs.cpp#L1176](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L1176), [RCLConsensus.cpp#L1067](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/consensus/RCLConsensus.cpp#L1067), [RCLConsensus.cpp#L1040](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/consensus/RCLConsensus.cpp#L1040)

## 3. After a start

A healthy node walks up the list once: disconnected, connected, syncing, tracking, full,
and a validator then shows proposing. Example: One validator on postfiatd 1.0.9, read on 2026-12-20 after 16.9 days of uptime. Each mode was entered exactly once.

| Mode | Times entered | Time spent |
| --- | --- | --- |
| `disconnected` | 1 | 2.179 s |
| `connected` | 1 | 35.008 s |
| `syncing` | 1 | 2.003 s |
| `tracking` | 1 | 0.000029 s |
| `full` | 1 | the rest (16.9 days) |

## 4. Changes of state

| From | To | Normal after a start? | Cause | Source |
| --- | --- | --- | --- | --- |
| (start) | disconnected | yes | Every start begins here. The counter for disconnected starts at 1 for this reason. | [NetworkOPs.cpp#L166](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L166) |
| disconnected | connected or syncing | yes | The peer count reached the minimum. | [NetworkOPs.cpp#L1079](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L1079) |
| connected | syncing | yes | A validated ledger under one minute old arrived. | [NetworkOPs.cpp#L2551](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L2551) |
| syncing | connected | no, look into it | The newest validated ledger became a minute old: validated ledgers stopped arriving. | [NetworkOPs.cpp#L2556](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L2556) |
| connected or syncing | tracking | yes | End of a round in which the node no longer needs a ledger from the network. | [NetworkOPs.cpp#L2201](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L2201) |
| connected or tracking | full | yes | End of a round; the parent of the current ledger closed within two close-time steps. | [NetworkOPs.cpp#L2213](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L2213), [NetworkOPs.cpp#L2215](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L2215) |
| full or tracking | connected or syncing | no, look into it | The node found that most of the network is on a different ledger (log: "We are not running on the consensus ledger"), or its view of the previous ledger changed during a round. | [NetworkOPs.cpp#L1968](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L1968), [NetworkOPs.cpp#L1975](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L1975), [NetworkOPs.cpp#L2227](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L2227) |
| full | tracking | no, look into it | At the start of a round the node did not hold the ledger before its current one (log: "Don't have LCL, going to tracking"). | [NetworkOPs.cpp#L2065](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L2065) |
| any | disconnected | no, look into it | The peer count fell below the minimum (log: "Node count (N) has fallen below required minimum"). | [NetworkOPs.cpp#L1050](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L1050), [NetworkOPs.cpp#L1054](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L1054) |
| tracking or full | connected | no, look into it | The node became amendment blocked or its validator list expired. It cannot rise above connected until that is fixed. | [NetworkOPs.cpp#L1843](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L1843), [NetworkOPs.cpp#L1874](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L1874), [NetworkOPs.cpp#L2560](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L2560) |
| proposing | validating (label only) | no, look into it | The node stayed full but left the proposer role for a round: it bowed out, or it was on the wrong ledger and switched. state_accounting does not count this; the log line "Consensus mode change before=proposing, after=..." does. | [Consensus.h#L1820](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/consensus/Consensus.h#L1820), [Consensus.h#L1113](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/consensus/Consensus.h#L1113), [RCLConsensus.cpp#L937](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/consensus/RCLConsensus.cpp#L937) |

## 5. The fields

| Field of `server_info` | Meaning | Source |
| --- | --- | --- |
| `server_state` | The current mode. On an admin connection a full node shows proposing or validating instead of full when those apply. | [NetworkOPs.cpp#L1176](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L1176), [NetworkOPs.cpp#L1179](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L1179) |
| `state_accounting.<mode>.transitions` | How many times the node entered that mode since the process started. Text holding a whole number. disconnected starts at 1. | [NetworkOPs.cpp#L4845](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L4845), [NetworkOPs.cpp#L166](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L166) |
| `state_accounting.<mode>.duration_us` | Microseconds spent in that mode since the process started, including the current stretch up to the moment of the call. Text holding a whole number. | [NetworkOPs.cpp#L4853](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L4853), [NetworkOPs.cpp#L4866](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L4866) |
| `server_state_duration_us` | Microseconds since the node last changed mode. Proposing and validating are labels on full, so this is the time since the node last entered full, not the time it has been proposing. | [NetworkOPs.cpp#L4878](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L4878) |
| `initial_sync_duration_us` | Microseconds from process start to the first time the node reached full. Absent until then. | [NetworkOPs.cpp#L4849](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L4849), [NetworkOPs.cpp#L4880](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L4880) |
| `uptime` | Whole seconds since the process started. It should equal the five durations added together, give or take a second. |  |

- There are five counted modes. proposing and validating are not among them: both are counted as full. ([NetworkOPs.h#L68](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.h#L68), [NetworkOPs.cpp#L872](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L872))
- All counters restart from zero when the process restarts. Nothing is kept across restarts. ([NetworkOPs.cpp#L143](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L143))
- The node writes "STATE->" with the new mode to its log at every change of mode, at info level. ([NetworkOPs.cpp#L2570](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L2570))
- A node that leaves full has also stopped proposing. A node can stop proposing without leaving full (the consensus modes are proposing, observing, wrongLedger and switchedLedger); only the log shows that. ([ConsensusTypes.h#L61](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/consensus/ConsensusTypes.h#L61), [RCLConsensus.cpp#L937](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/consensus/RCLConsensus.cpp#L937))
- The counters are exact, not sampled: every change of mode is counted when it happens. ([NetworkOPs.cpp#L4845](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L4845))
- Each stretch is rounded down to a whole microsecond when it is added, and the time to the first full is measured separately. The durations before the first full can therefore add up to a few microseconds less than initial_sync_duration_us (1 microsecond less on the example node). ([NetworkOPs.cpp#L4853](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L4853), [NetworkOPs.cpp#L4849](https://github.com/postfiatorg/postfiatd/blob/32723c15e686a2088f2c83017a6ff909d93822cd/src/xrpld/app/misc/NetworkOPs.cpp#L4849))

## 6. What `statecheck.py check` grades

The limits are this reference's choices, not values from the node. They are in
`states.json` under `limits`.

| Rule | What | OK | WARN | FAIL | UNKNOWN | Why |
| --- | --- | --- | --- | --- | --- | --- |
| `accounting_complete` | state_accounting is present, with a duration and a transition count for each of the five modes. | all ten figures are whole numbers | never | never | anything is missing or not a whole number; every other rule is then UNKNOWN too | Nothing below can be computed without it. |
| `current_state` | The state the node reports now. | proposing (with --role node: full, validating or proposing) | validating or full on a validator; any other state held for at most 300 s | disconnected, connected, syncing or tracking for more than 300 s | a state name this reference does not list | A validator earns its place by proposing. Short stays in the lower modes happen at every start. |
| `initial_sync` | Time from process start to the first full. | at most 600 s | longer than 600 s; or not reached yet and the node has been up at most 1800 s | not reached and the node has been up more than 1800 s | never | A node with a healthy database and network reaches full within a few minutes. |
| `full_exits` | Times the node left full since the start, per day (counting at least one day). | at most 0.1 per day | more than 0.1 and at most 2 per day | more than 2 per day | never | Every exit from full is a stretch in which a validator did not propose. |
| `full_share` | Share of the time since the first full that the node spent in full. | at least 99.9 % | at least 99 % and under 99.9 % | under 99 % | the node has not reached full yet | Counts how long the exits lasted, not only how many there were. |
| `disconnects` | Times the node fell below its peer minimum after the start, per day (counting at least one day). | at most 0.1 per day | more than 0.1 and at most 2 per day | more than 2 per day | never | Losing every peer points at the host's network, not at the node. |
| `figures_consistent` | The figures agree with each other. | the five durations add up to uptime within 5 s; the current stretch is not longer than the total for its mode; the counts fit the current mode | any of these does not hold | never | never | A mismatch means the input was edited, cut, or comes from a build that counts differently; the other grades should not be trusted then. |
| `proposing_exits_in_log` | Only with --log: rounds in the log in which the node left the proposer role. | none | 1 to 5 in the file | more than 5 in the file | the file has no consensus mode lines | This is the only place where leaving the proposer role without leaving full is visible. |

The overall result is the worst grade: FAIL, then WARN, then UNKNOWN, then OK.

## 7. What the figures cannot tell

- When a change of mode happened. The counters give how often and how long in total; the
  time of each change is in the log (`STATE->`).
- Anything from before the last restart.
- Whether the validations the node signed agreed with the network. Use an agreement report for that.
