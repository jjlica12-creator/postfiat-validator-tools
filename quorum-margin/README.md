# quorum-margin

How many UNL validators can fail before the network stops validating ledgers, and how close has it come? Read-only, public data only, Python standard library.

```bash
python3 quorum_margin.py selftest            # bounds vs exhaustive search + negative controls, offline
python3 quorum_margin.py collect             # about 30 requests, 1 per second -> raw.jsonl
python3 quorum_margin.py report raw.jsonl    # -> result.json, report.md (offline)
./crosscheck.sh result.json                  # recompute with curl, jq and awk from fresh downloads
```

Sources: node RPC `server_info` and `ledger_entry` (negative UNL), the published validator list, and VHS daily per-validator reports.

**Bounds, not measurements.** A daily report gives the number of missed validations, not which ledgers. `avg_missing` is exact; simultaneous misses are given as the lowest and highest values any overlap allows. The selftest proves the formulas against every possible placement on small cases.

**INSUFFICIENT_DATA.** A day counts only if every current UNL member has a complete report over the same number of ledgers. Other days show the reason and no numbers.

**Limits.** Today's list and quorum are applied to past days, so members that have since left are not counted. VHS gaps look like misses, and ledgers that never validated are not in the totals. The quorum is the value the queried node reports. Hashed ids are pseudonyms, not anonymity. A shared parent domain is about the declared web page, not where the validator runs.

`runbook.md`: what to do when the margin shrinks and how to keep two validators from being down together (paper only). `sample/`: unmodified Dec 13, 2026 testnet run.
