# Findings: real run on a Post Fiat testnet validator, 2026-12-18 20:31 UTC

Run by `run_live.sh` (transcript: `transcript-run2.txt`; files: `run/snapshot.json`,
`run/result.json`). Overall PASS: 29 pass, 0 warn, 0 fail, 0 unknown. No UNKNOWN or divergent
check in this run.

| What | Local node | Public RPC | Expected |
| --- | --- | --- | --- |
| Base fee (FeeSettings, hex `a`) | 10 drops | 10 drops | 10 |
| Account reserve | 10,000,000 drops | 10,000,000 drops | 10,000,000 |
| Owner reserve | 2,000,000 drops | 2,000,000 drops | 2,000,000 |
| FeeSettings form | legacy | legacy | - |
| Validated ledger | 9021665 | 9021666 | gap 1 (limit 5) |
| Server state | proposing | full | synced |
| `load_factor / load_base` | 256 / 256 = 1.0 | 256 / 256 = 1.0 | at most 1 |
| Open-ledger level / reference | 256 / 256 = 1.0 | 256 / 256 = 1.0 | at most 1 |
| Queue | 0 of 2000 | 0 of 2000 | at most 10 % |
| Open ledger size / expected | 1 / 32 | 1 / 32 | - |
| Median fee | 5000 drops | 5000 drops | - |
| Network id / version | 2025 / 1.0.9 | 2025 / 1.0.9 | 2025 / same |

- The two views were one ledger apart and hold the same settings; no fee escalation anywhere.
- `server_state`, `server_info` and `fee` agree with the FeeSettings object on both nodes
  (7 of 7 comparisons each).
- Cross-check (`crosscheck.sh`): 39 MATCH, 0 MISMATCH in run 2. In run 1 it printed six false
  MISMATCH lines (`1` against `1.0` compared as text); that was a defect in the cross-check
  script, fixed before run 2. The tamper control then reported exactly the 3 changed numbers.
- The container's start time and restart count were the same before and after both runs.
