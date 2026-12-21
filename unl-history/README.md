# unl-history

A history of the Post Fiat testnet Dynamic UNL scoring rounds for validator operators:
how often seats change, how long validators keep them, how far scores move from one
round to the next, and the scores behind every seat change. Public data only: the script
reads the round files the scoring service publishes and never contacts a validator.

- [`REPORT.md`](REPORT.md): the report for rounds 3 to 36 (May 5 to Dec 15 2026), generated
  by the script; do not edit it by hand. [`result.json`](result.json) holds the same figures.
- [`unl_history.py`](unl_history.py): fetch, report and self-test. Python 3.8+, standard
  library only.
- [`rederive.sh`](rederive.sh): recomputes 21 figures of the report with `jq` straight from
  the fetched files and compares them with `result.json`. It shares no code with the script.
- [`fetch_index.json`](fetch_index.json): every URL requested for the report, its HTTP
  status and, for each file received, its size and SHA-256.
- [`transcript.txt`](transcript.txt): the commands and output of the run that produced the
  files above.

## Use

```bash
python3 unl_history.py selftest                      # constructed rounds, hand-worked numbers
python3 unl_history.py fetch --out data              # about 140 small requests, about a minute
python3 unl_history.py report --in data --md REPORT.md --json result.json
sh rederive.sh data result.json                      # needs jq; exit status 1 on any mismatch
```

`fetch` reads `rounds?limit=100`, `config` and, for each round, the selected UNL and the
score files (`--base` points it at another scoring API, `--pause` sets the delay between
requests). The raw round files are not kept in this repository: they carry full validator
keys. `fetch_index.json` lets you check that you fetched the same bytes. The round list
(`live/rounds.json`) changes whenever a new round is published; the per-round files should not.

## What the report holds

1. **Rounds**: candidates, seats, seats gained and lost, the lowest score inside the UNL
   and the highest outside it, and whether the round's own `previous_unl` file agrees with
   the round before.
2. **Seat tenure** per validator: rounds on the UNL, longest unbroken run, times dropped
   and re-admitted.
3. **Score movement** between consecutive rounds: model score, final score, and the five
   model sub-scores, for all candidates and for seated validators.
4. **Every seat change** with the scores before and after.
5. **What this means for an operator**, written from the figures above, and the limits.

Validator keys are shortened to the first 5 and last 3 characters.

## Which score is which

Each round's `validator_scores` file holds the model's score and five sub-scores per
validator. From round 16 a `final_scores` file adds a final score computed from a published
formula, and the seat selection uses that. The report says per round which one the
selection used, and section 3 never mixes the two.

## Self-test case

`selftest` builds four usable rounds (1, 2, 4, 5; round 3 is listed as failed and has no
files) for six validators A to F and compares 64 results with numbers worked out by hand.
`write-case --out DIR` writes the same rounds as files, so `report --in DIR` shows them.

| round | layout | selection score | UNL |
| --- | --- | --- | --- |
| 1 | flat | model: A 90, B 80, C 70, D 60 | A B C |
| 2 | staged | model: A 90, B 60, C 75, D 85, E 50 | A C D |
| 4 | staged | final: A 89, B 85, C 72, D 45, E 86 (model: 88, 82, 75, 40, 91) | A B C E |
| 5 | staged | final: A 89, B 85, C 70, D 78, F 74 (model: 88, 82, 60, 80, 95; E absent) | A B C D |

By hand: model-score changes are 0, 20, 5, 25 (1→2), 2, 22, 0, 45, 41 (2→4) and 0, 0, 15, 40
(4→5): 13 changes, sum 215, mean 16.54, median 15, nearest-rank p90 41 (the 12th of 13),
4 of 13 unchanged (30.8%), 7 of 13 of ten points or more (53.8%). Final-score changes exist
only for 4→5: 0, 0, 2, 33, mean 8.75. B is seated in rounds 1, 4 and 5: three rounds, longest
run two, dropped once, re-admitted once. E is seated once, dropped in round 5 while not
scored, and has not returned.

## Limits

- The report describes what was published. It does not re-check hashes, signatures or the
  selection itself ([`unl-round-verify/`](../unl-round-verify/) does that).
- Rounds 3 to 6 use an older flat file layout with the same fields; rounds 3 to 15 publish
  only the model's score. Round 2 failed and has no files.
- The notes on seat changes ("score fell 10 or more", "score within 10") are score
  arithmetic, not the scoring service's stated reasons.
- Selection settings (cutoff, seat cap, minimum gap) are read from today's `config`; early
  rounds do not state theirs.
