# tx-disputes

Disputed transactions in consensus, counted from a postfiatd node's `debug.log`.

When validators start a round with different transaction sets, a node writes lines such as

```
LedgerConsensus:NFO No change (NO) on <tx id> : weight 4, percent 40, round(s) with this vote: 1
LedgerConsensus:NFO Position change: CTime 851320843, tx <set id>
LedgerConsensus:NFO Consensus built old ledger: 9149425 <= 9149425
```

- [`NOTE.md`](NOTE.md) explains each line, with references to the postfiatd source at tag
  `v1.0.9`, and says what an operator can and cannot conclude from them.
- `txdisputes.py` reads one log file and reports, per round and per disputed transaction,
  how the dispute went, with totals per hour and a comparison of round times.
- [`sample-run/REPORT.md`](sample-run/REPORT.md) is one run over a nine-hour rotated log of
  a testnet validator (postfiatd 1.0.9, 24 proposing peers).

Python 3 standard library only. Read-only: the tool reads a file and writes the output
files you name. No node keys, addresses or host names are in the inputs or outputs;
transaction ids and ledger hashes are public ledger data.

## One run, in short

10,720 rounds in nine hours. 459 of them (4.28 %) had at least one disputed transaction,
514 in all. In 430 our first vote was NO (a minority of peers had the transaction, we did
not), in 84 it was YES. 480 of the 514 had a single line; none had more than two. Our vote
was never seen to change. With the close time agreed, 13.0 % of disputed rounds took a
fourth second, against 0.26 % of undisputed ones. 406 rounds had a `Position change`
line, only 11 of them a dispute. `Consensus built old ledger` appeared 14 times, never in a
disputed round.

## Use

On the validator host (read-only; the log lives inside the container):

```sh
F=/var/log/postfiatd/debug.log-YYYYMMDD-HHMMSS      # a rotated file does not change any more
sudo docker exec postfiatd cat $F | gzip -1 > debug.log.gz
```

Then, anywhere:

```sh
python3 txdisputes.py parse debug.log.gz --report REPORT.md --json result.json \
        --disputes disputes.csv --rounds rounds.csv.gz
```

The tool ignores every line it does not need, so the whole log can be given to it. To
move less data, keep only the lines it uses; `sample-run/host-read.txt` has the exact
filter used for the sample run.

Options: `--slow-ms N` (a round counts as slow from N ms, default 3500), `--name` (file
name shown in the outputs), `--source "Label=value"` (extra row in the report's input
table), `--section "Title=file"` (append a text file to the report).

## Outputs

| File | Content |
| --- | --- |
| `REPORT.md` | Tables: lines counted, rounds, disputed transactions, first vote and weight, round time disputed against undisputed, per hour, limits. |
| `result.json` | The same figures, for scripts. |
| `disputes.csv` | One row per transaction per round: lines, first and last vote, whether both votes were seen, first and last pass, whether it still had a line in the round's last pass, weights, percents, counter, voters in the first pass, yes votes that give the first weight. |
| `rounds.csv.gz` | One row per round: start, time to the cutoff in microseconds, passes, proposers, disputes, position changes, sets proposed, close-time split, old-ledger line, accepted line seen. |

How a round is put together: it starts at `NetworkOPs ... Consensus time for #N` and ends
at the first `Converge cutoff` line after it. Each `Proposers:` line closes one pass of the
position update; dispute lines belong to the pass whose `Proposers:` line follows them. A
round with no cutoff line in the file is left out of the figures.

## Tests

```sh
python3 selftest.py     # 286 checks, one line each
python3 mutants.py      # 212 deliberate errors in the tool; each must fail the self-test
sh reproduce.sh         # both of the above, then rebuilds sample-run/ three times and
                        # compares it byte for byte, then compares 20 figures with awk
```

`fixture/fixture.log` is a hand-made log with one round per case; `fixture/README.md`
lists them. `second-opinion.awk` counts 20 of the figures without using the tool.
`sample-run/transcript.txt` is `reproduce.sh` run on a fresh clone.

## Limits

- Info-level logs do not say when our vote changed, which peer disagreed, or whether a
  disputed transaction entered the ledger.
- `yes_first` in `disputes.csv` assumes every proposer of that pass had a vote on the
  transaction. Peers whose proposed set the node did not hold yet have none.
- Round time is from the round start line to the cutoff line, so it includes the open
  phase. The node's timer runs once a second, which is why times sit near 3000 and 4000 ms.
- One node, one nine-hour window, a quiet testnet. The shares will differ under load.
- For the sample run the log file was read twice on the host, not once: the first filter
  had a wrong partition name for one line. `sample-run/host-read.txt` shows both runs and
  that the bytes were the same.

Built by a validator operator with Claude Code (AI-assisted). Review before running it on
your own host.
