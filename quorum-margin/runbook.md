# Runbook: network quorum margin (paper procedure)

Nothing here restarts a node or changes its config. Numbers are from the Dec 13, 2026 testnet run: 25 UNL validators, live quorum 17, so 8 can fail and the 9th stops validation. Recompute them if the list or quorum changes.

## 1. Read the live margin

```bash
RPC=https://rpc.testnet.postfiat.org
curl -s -d '{"method":"server_info"}' $RPC | jq '.result.info | {quorum: .validation_quorum, proposers: .last_close.proposers, age: .validated_ledger.age, state: .server_state}'
```

Live margin is about `proposers - quorum`. A validator does not count itself in `proposers`, so add 1 when you ask your own proposing node. Take 5 readings 10 s apart and use the lowest.

## 2. Act on it

| Margin | Level | What to do |
| --- | --- | --- |
| 6 to 8 | Normal | Maintenance is fine, one validator at a time (section 3). |
| 4 to 5 | Watch | Postpone your own maintenance. Find who is missing: VHS `/validators`, `agreement_1h.missed` above 60 (about 3 minutes). Tell the operator channel. |
| 1 to 3 | Serious | Nobody restarts, upgrades or reconfigures anything. Ask the missing operators for an ETA. Check for a common cause: same version, same provider, a list change the same day. |
| 0 | Critical | One more failure stops the network. Keep your node running even if it looks unhealthy, unless it is signing wrong ledgers. |
| below 0 | Halted | `validated_ledger.age` climbs past 20 s. Save `server_info`, `consensus_info`, `peers` and the last hour of logs **before** anyone restarts. Restart only as the network team coordinates it. |

Do not delete the database, change the UNL or lower the quorum on your own node to "fix" a halt: that can fork you off the network.

## 3. Schedule maintenance so two validators are not down together

1. Read the margin. Below 6: postpone.
2. Check nobody else is down: `curl -s https://vhs.testnet.postfiat.org/v1/network/validators | jq '[.validators[]|select(.unl and .agreement_1h.missed>60)]|length'` must print `0`.
3. Announce start, expected length and rollback in the operator channel. One validator at a time; the first announcement has the slot.
4. No agreed slot? This proposal gives every validator its own 6-hour window each week without coordination: sort the hashed ids; number `p` (from 0) starts at Monday 00:00 UTC + 6 x `p` hours.

   ```bash
   grep '"rec":"validator"' raw.jsonl | jq -r .id | sort | awk '{h=(NR-1)*6; split("Mon Tue Wed Thu Fri Sat Sun",d," "); printf "%s %s %02d:00 UTC\n",$1,d[int(h/24)+1],h%24}'
   ```

   25 validators use 150 of the week's 168 hours. Above 28 validators, use 5-hour windows.
5. Finish, wait for `server_state` = `proposing` and 10 minutes of zero new misses, then release the slot.
6. Version upgrades: at most 2 validators per hour, and never past half of `can_fail` (4 today) until those nodes have proposed for an hour. All 25 run the same version, so a bad release is the one fault that could take everyone at once.

## 4. After an event

Run `collect`, `report` and `crosscheck.sh` once the UTC day has ended. Compare `two_down_max` and `below_quorum_max` with earlier days. Both are upper bounds: they say what the totals allow, not what happened. For the exact ledgers you need a recorded validation stream.
