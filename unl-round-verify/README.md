# unl-round-verify

Checks published Dynamic UNL scoring rounds from public data, and shows how close each validator is to gaining or losing its seat.

`unl_round_verify.py` (Python 3.8+, standard library only) downloads the artifacts a Post Fiat explorer serves and recomputes them with its own implementation of the published rules.

| Check | Compares |
| --- | --- |
| `hashes` | canonical-JSON SHA-256 of each file with the round's hash index and `verification_hashes.json` |
| `evidence` | validators in the evidence with validators scored; country and located-endpoint counts recounted |
| `diversity` | diversity sub-score from the published counts (rounds that use the formula) |
| `score` | final score from sub-scores and the round's own weights (rounds that use the formula) |
| `selection` | UNL and alternates, in order, from scores, cutoff, seat cap and minimum gap |
| `previous` | `previous_unl` input with the list selected one round earlier |
| `signed_vl` | keys and sequence inside the signed list with the selected UNL |

A round is `MATCH`, `MISMATCH` or `NOT_CHECKABLE`, always with a reason.

```bash
python3 unl_round_verify.py selftest
python3 unl_round_verify.py fetch --out data
python3 unl_round_verify.py verify --data data --json result.json --md result.md
./crosscheck.sh result.json
```

`fetch` makes about 330 GET requests, one at a time with a 0.2 s pause. `verify` works offline. `crosscheck.sh` recomputes the key figures with curl, jq and sha256sum. `runbook.md` covers a validator near the cutoff or off the list (paper only).

## Result on Dec 12, 2026 (testnet, `sample/`)

- 34 rounds listed: 29 `MATCH`, 5 `NOT_CHECKABLE`, 0 `MISMATCH`.
- Round 2 failed and published nothing. Rounds 3-6 don't publish their cutoff, seat cap and gap, so the selection can't be replayed.
- Rounds 7-15 had no score formula, so only the selection step is recomputed there, not the model's scores.
- The explorer serves whole-number agreement scores as `1` where the hashed original has `1.0`. The evidence file therefore fails a plain hash check in every round. The tool restores the `.0` and says so. The IPFS originals of rounds 3, 7, 16, 27, 34 and 35 match without any change.
- In round 35 only 1 of 58 validators had a located endpoint (44 of 65 in round 34), so 57 got the same diversity score, 20. The scoring service changed its endpoint handling the same day ([PR 111](https://github.com/postfiatorg/dynamic-unl-scoring/pull/111)).

## Limits

- It does not rerun the language model that produces the sub-scores, and does not check the signature on the signed list.
- `provider_validators` is taken as published. Only country and located-endpoint counts are recounted.
- The rules were written from the public specification and source of `postfiatorg/dynamic-unl-scoring`.
- Validators appear as `v_` plus 10 hex digits of SHA-256(master key). Master keys are public, so this is a label, not anonymity.
