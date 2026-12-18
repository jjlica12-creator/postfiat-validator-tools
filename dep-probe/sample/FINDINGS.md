# Findings from the sample run (one validator host, 2026-12-18 01:31 UTC)

Read-only run on a testnet validator (postfiatd 1.0.9 in Docker, Ubuntu 24.04, Python 3.12.3).
Result: OVERALL WARN, 23 PASS, 1 WARN, 0 FAIL, 0 UNKNOWN. Cross-check: 0 MISMATCH.

1. **WARN `dns.resolvers`: one upstream resolver.** systemd-resolved has a single upstream
   (a private address, the cloud provider's resolver). All name lookups on the host depend on it.
   The provider runs that address redundantly, so this is a note more than a fault.
2. **Five of nine time sources have been unreachable for 8 days** (`reach 0`, `LastRx 8d`).
   The check passes because four sources answer and one is selected (offset 2 microseconds),
   but the five dead entries are pool servers that stopped answering on the same day. Not investigated further.
3. **Validator-list site healthy:** status `same_sequence`, refreshed 110 s before the snapshot
   (interval 5 min), HTTP 200, certificate valid 75.5 more days.
4. **Shortest certificate among the dependencies:** the public RPC, 36.2 days left
   (`notAfter Jan 23 06:03:06 2027 GMT`), above the 21-day WARN line.
5. **Slowest dependencies:** VHS and the explorer, about 215 ms to connect (TCP + TLS); far below the 1,500 ms WARN line.
6. **Clock drift if every time source were lost:** chrony reports a frequency error of 5.6 ppm,
   which is about 0.49 s per day (calculated: 5.616e-6 x 86,400 s).
7. **Defect found by the first live run (in the run script, not the tool):** `run_live.sh`
   passed the RPC request without quotes around the JSON, so the node rejected it. The tool
   graded the validator-list check UNKNOWN (exit 3) instead of guessing. `transcript-run1.txt`
   is kept as that real UNKNOWN case; `transcript-run2.txt` is the run after the fix.

No change was made on the host: container start time, restart count and image id, and the
SHA-256 of both resolver files, are identical before and after (`diff` exit 0 in both transcripts).
Addresses are stored only as `<ip:CLASS#N>` placeholders; the scan for address and key
patterns over everything the run wrote prints 0.
