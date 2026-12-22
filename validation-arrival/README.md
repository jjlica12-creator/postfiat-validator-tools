# validation-arrival

How quickly does each validator's validation reach a node? `val_arrival.py` answers that from
the node's own `debug.log`: one pass over the file, read-only, Python standard library only, no
RPC call and no network.

[`REPORT.md`](REPORT.md) is one live run on a postfiatd 1.0.9 testnet validator
(2026-12-22, 03:00 to 05:25 UTC, 2,883 rounds, 25 validators).

## What the run showed

- Every round is one burst of votes about 1.2 s long (median 1,156.0 ms from first to last
  vote, 95th percentile 1,670.2 ms), every 3 s.
- The node reached its quorum line a median of 251.0 ms after its own validation
  (95th percentile 811.8 ms, longest 898.5 ms). In 2 rounds the quorum line came first.
- This node's own vote was usually in the middle of the burst (median position 10 of 25).
  Five other validators were usually recorded before it.
- The slowest validator from this vantage point had a median delay of 588.0 ms and its vote came
  after the quorum line in 71.5 % of the rounds. Two of 24 were after the quorum line in more
  than half of the rounds.
- Only one vote was missing in 2,883 rounds (24 other validators), and no round had two votes
  from one validator.

These are one node's measurements over 2.4 hours. Read the limits in the report before
drawing conclusions about another operator's validator.

## Use it on your own validator

```sh
# 1. take a copy of the log (or point --log at the live file; it is only read)
docker exec postfiatd cat /var/log/postfiatd/debug.log > debug.copy.log

# 2. everything in one go, with a transcript
sh run_live.sh debug.copy.log > transcript.txt 2>&1      # DOCKER="sudo docker" if needed

# or step by step
python3 val_arrival.py selftest
python3 val_arrival.py extract --log debug.copy.log --out events.txt.gz
python3 val_arrival.py report  --events events.txt.gz --out-json result.json --out-md REPORT.md
python3 val_arrival.py check   --events events.txt.gz --result result.json --report REPORT.md
```

`extract` needs the node's default log level (the `Validations:NFO` lines). It finds the node's
own key by itself: it is the key whose vote line comes directly before the `CNF Val` lines.

## How votes are given to rounds

The vote lines (`Recording vote with master key`) carry no ledger number, so the tool has to
decide by time which round a vote belongs to.

1. A round is one vote by this node. The ledger it belongs to is read from the
   `Consensus time for #N` line that follows (the round validates ledger N - 1).
2. The file is cut into bursts wherever no vote was recorded for 500 ms (`--silence-ms`).
3. A vote in the same burst as exactly one neighbouring own vote belongs to that round.
4. Any other vote (a straggler between bursts) goes to the round before it if that round has no
   vote from this validator yet, otherwise to the round after it on the same condition,
   otherwise it is counted as not placed.
5. The quorum line (`Advancing accepted ledger to N`) is matched by ledger number, not by time.
6. The first and the last round can be cut by the file's edges and are left out.

The report shows how much this rule had to do: in the sample run 69,034 votes were in a burst
with an own vote, 205 were stragglers, 2 could not be placed between rounds, and in 2,882 of
2,883 rounds every one of the 25 validators ended up with exactly one vote. Setting the silence
to 400 or 600 ms moved 2 and 1 votes.

A first version cut rounds at a fixed 500 ms before the node's own validation. A trial run on
the same log copy showed that was wrong (other validators are often recorded more than 500 ms
before this node validates: 175 rounds came out with a vote missing next to a round with two).
The rule above replaced it before the recorded run.

## What the report contains

- Per validator: votes, rounds with no vote, rounds with two or more, votes recorded before
  the node's own validation, median / 95th percentile / min / max delay after the node's own
  validation, median and 95th percentile after the round's first vote, median and most common
  arrival position, and how often the vote came after the quorum line.
- Per round: round length, first-to-last vote, own validation to quorum line (with a
  histogram), the quorum named in the line and how many votes were recorded by then.
- Limits: one vantage point, delay measured from the node's own validation, votes given to
  rounds by time, one host clock, a log line specific to postfiatd, one log file.

Percentiles are nearest-rank; medians of an even count are the mean of the two middle values.
All arithmetic is in whole nanoseconds, so the output is the same on every machine.

## Files

| File | What it is |
| --- | --- |
| `val_arrival.py` | the tool (`extract`, `report`, `check`, `selftest`) |
| `run_live.sh` | one recorded run: container state before and after, self-test, extract, report, check, and a second opinion with grep / awk / sort |
| `REPORT.md` | the report of the sample run |
| `result.json` | the same numbers, machine-readable (times in ns) |
| `events.txt.gz` | what `extract` kept from the log: times, shortened keys, ledger numbers. Enough to recompute everything |
| `transcript.txt` | unedited output of `run_live.sh` for the sample run |
| `SHA256SUMS` | hashes of the files above |

## Commands of the sample run

On the validator host, in an empty folder holding `val_arrival.py` and `run_live.sh`:

```sh
sudo docker exec postfiatd cat /var/log/postfiatd/debug.log > ../debug.snapshot.log   # 05:25:23 UTC, the one read of the live log
DOCKER="sudo docker" nice -n 10 sh run_live.sh ../debug.snapshot.log > transcript.txt 2>&1
```

The log copy itself is not published (it holds full validator keys and peer addresses). Its
size and SHA-256 are in the report.

## Check it yourself

```sh
shasum -a 256 -c SHA256SUMS
python3 val_arrival.py selftest      # 57 checks, one line each, negative controls included
python3 val_arrival.py check --events events.txt.gz --result result.json --report REPORT.md
```

`check` recomputes `result.json` and `REPORT.md` from `events.txt.gz` and compares them byte for
byte. The self-test uses a small hand-worked log (its expected values are worked out in the
comment above `fixture()`), and its negative controls show that a vote moved by 1 ms, a changed
number, an edited report or a full key in the events file all make `check` fail.

In `transcript.txt` the last block is a second opinion that does not use the tool: `awk`
matches own votes and quorum lines by ledger number and gets the same count, median, minimum
and maximum, to the nanosecond.

## Privacy and safety

- Read-only: the tool opens the log for reading and writes only the files named with `--out`.
- Validator keys are shortened to the first five and last three characters before anything is
  written. The account named on each vote line is not read. Peer addresses are never read.
- `run_live.sh` reads `docker inspect` before and after and prints one hash over the settings,
  never the settings.
