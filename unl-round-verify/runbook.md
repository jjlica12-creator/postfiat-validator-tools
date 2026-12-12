# Runbook: validator close to losing its UNL seat, or dropped (paper only)

Nothing here changes a node. Anything that would (an upgrade, a restart, a config edit) is the operator's own decision, outside this runbook.

## How a seat is decided

1. Five sub-scores give a final score: `min(floor((50*consensus + 20*reliability + 10*software + 10*diversity + 10*identity) / 100), consensus + 25)`.
2. Scores below 40 are out.
3. Incumbents above 40 keep their seats, up to 25 seats. A challenger takes the weakest seat only with a score at least 3 points higher. Ties are broken by key.

The numeric limits are per round: read them in `result.json` (`cutoff_cap_gap`). The gap was 5 up to round 18 and the cap was 20 up to round 24.

## Look up your validator

```bash
python3 unl_round_verify.py fetch --out data
python3 unl_round_verify.py verify --data data --json result.json --md result.md
ID=$(python3 unl_round_verify.py id < my_public_master_key.txt)
grep "$ID" result.md
```

Rounds run weekly (`cadence_hours` 168 in the public config).

| `points to flip` | Meaning | Do |
| --- | --- | --- |
| -1 or -2 | One small sub-score drop loses the seat if the others stay the same | Work through the table below today |
| -3 to -5 | Normal in a tight field | Check again after the next round |
| -6 or lower | Comfortable | Nothing |
| positive | No seat; this many points short | Look for the weakest sub-score |

The figure assumes every other score stays the same, so it is a distance, not a forecast.

## Which sub-score moved?

Compare your entry in the last two `rounds/NNN/outputs/validator_scores.json` (diversity: `outputs/final_scores.json`).

| Sub-score | Weight | Look at, read-only | Seen in rounds 6-35 |
| --- | --- | --- | --- |
| consensus | 50 | `agreement_1h/24h/30d` in `inputs/validator_evidence.json`; then `server_info`: `server_state`, peers, validated ledger age | 6 of 31 exits had consensus 10 or less. Four were below the cutoff, with 24 h agreement between 0% and 9% |
| software | 10 | `server_version` and `fails_minimum_safe_version` in the evidence | 4 of 31 exits had software 0 (one in round 24, three in round 27) |
| diversity | 10 | `country_validators`, `provider_validators` and `resolved_endpoints` in `inputs/diversity_inputs.json` | If `resolved_endpoints` falls for everyone, the cause is data collection, not your node (round 35: 1 of 58 located) |
| identity | 10 | `domain_verified` in the evidence; your domain's attestation file over HTTPS | - |
| reliability | 20 | 30-day agreement and recent gaps | Recovers as missed days leave the 30-day window |

The other 21 exits were ranking losses with consensus 90 or more and software 95 or more. A healthy node can lose a seat by a point or two.

## If you dropped off

1. Is it real? `verdict` should be `MATCH` for the round, and `signed_vl` should be `ok`. If either is `MISMATCH`, save the `data/` folder and report the round number and the failing check to the Post Fiat team. Change nothing on the node.
2. Read `exits` for the round: `below cutoff` means an outage or consensus problem, so treat it as an incident. `lost seat on score` means ranking.
3. Keep the node running as it is. A node off the UNL still validates, is still scored, and can return: several ids appear under `entries` after an earlier exit.
4. Don't restart "to fix the score". Missed validations lower consensus and reliability for up to 30 days.
5. Write down the round, score, weakest sub-score, cause and the date of the next round. Check again after it.

## Stop and ask a second person if

- `server_state` is not `proposing` or `full`, or the validated ledger age keeps growing
- your published key or domain is not the one you expect
