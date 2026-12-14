# Validator signing-key (token) rotation: tabletop runbook

**Status: paper drill. None of these steps were executed.** It describes how an operator
of a postfiatd validator would rotate the ephemeral signing key (issue a new validator
token) and how to prove, with `manifest_rotation_check.py`, that the network has seen it.
Keys below are placeholders; never paste a real token or key file anywhere.

## Background (what actually changes)
- The **master key** (`nH…`) is the validator's identity on the UNL. It does not change
  in a normal rotation. Its secret lives in `validator-keys.json`, which should be **offline**.
- The **validator token** in the node config (`[validator_token]`) holds a manifest plus the
  **ephemeral signing key** (`n9…`). Creating a new token raises the manifest **sequence** by 1
  and gives a new signing key. Peers accept the higher sequence and drop the old signing key.
- Sequence `0xFFFFFFFF` means the master key is **revoked** (permanent; that is a different,
  emergency procedure and is not covered here).

## When to rotate
- The node's host or config file may have been exposed (token leaked).
- Planned hygiene (e.g. yearly), or moving the validator to a new host.

## Preconditions (all must be true before starting)
1. Health is green: node `proposing`, peers > 10, validated ledger age < 10 s, agreement 100%
   last full day (e.g. `postfiat-health-report`).
2. Baseline recorded: `manifest_rotation_check.py check --key <MASTER> --source local=… --source public=…`
   shows `OVERALL: PASS` and the current `seq` (example: `2`). Save the JSON.
3. You have offline access to `validator-keys.json` and the `validator-keys` tool on an
   **offline** machine, plus a tested, encrypted backup of `validator-keys.json`.
4. A backup copy of the current node config (with the old token) exists, readable by root only.
5. Not close to a Dynamic UNL scoring round or a planned network upgrade; a quiet window
   with someone watching for at least 30 minutes after the change.
6. Quorum margin allows a short outage of this validator (one restart is ~1–3 min of not
   validating).

## Steps (paper only)
1. **Offline:** `validator-keys create_token --keyfile /path/validator-keys.json`
   → prints a new `[validator_token]` block; the key file's `token_sequence` goes up by 1.
   Back up the updated key file (it now records the new sequence).
2. Copy only the new token block to the validator host over a secure channel. Do not put it
   in shell history, chat, tickets or git.
3. Replace the `[validator_token]` block in the node config (root-only file permissions).
   Diff old vs new config and confirm only the token lines changed.
4. Restart the validator container in the quiet window (this is the only disruptive step).
5. Watch `server_info` until `server_state` is `proposing` again and `pubkey_validator`
   still shows the **same master key**.

## Verify propagation (network-wide)
1. Run the checker against the local node and the public RPC:
   ```
   python3 manifest_rotation_check.py check --key <MASTER> \
     --source local=http://127.0.0.1:5005 --source public=https://rpc.testnet.postfiat.org
   ```
   Expected right after restart: local `seq` = old + 1 with a new ephemeral key. The public
   node may briefly still show the old `seq` → `OVERALL: WARN` with `SEQ_MISMATCH` and
   `EPHEMERAL_MISMATCH`. That is propagation in progress.
2. Re-run every minute. Done when it returns `OVERALL: PASS` with both sources on the new
   `seq` and the same new ephemeral key. Add more `--source` entries (other public nodes)
   for a wider view.
3. Escalate if after 15 minutes any source still shows the old sequence, any source shows
   `INCONSISTENT` (blob and details disagree), or the admin check reports `KEY_MISMATCH`.
4. Afterwards: agreement for the day stays at ~100%, VHS shows the new signing key.

## Rollback notes
- You **cannot** go back to the old token once peers have seen the higher sequence: they
  ignore lower sequences, so a node signing with the old key would not be trusted.
- "Rollback" therefore means **roll forward**: if the new token is broken (e.g. pasted
  wrong, node will not start), restore the config backup only to get the node running,
  then generate **another** token (sequence + 2) offline and repeat steps 2–5.
- If the node will not start with any token, keep the master key offline, fix the host,
  and only then issue a fresh token. Do not copy `validator-keys.json` onto the validator.
- If the master key itself is suspected compromised, stop: that needs revocation and a
  new master key, which means a new UNL identity. Coordinate with the network first.

## Drill checklist (tick on paper)
- [ ] Baseline JSON saved, `PASS`, sequence noted
- [ ] Offline machine and key-file backup confirmed
- [ ] Config backup taken, permissions root-only
- [ ] Quiet window and quorum margin checked
- [ ] Expected checker states known: `WARN SEQ_MISMATCH` during, `PASS` with seq+1 after
- [ ] Roll-forward plan understood (no going back to old sequence)
