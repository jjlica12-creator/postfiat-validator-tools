# swap-activity

Is swap hurting a validator, or is the swapped memory just cold? A short operator
note, a read-only collector, and a small tool that turns a series of samples into
rates, reconciliation rows and a grade per check.

| File | What it is |
| --- | --- |
| `NOTE.md` | the counters, how host, cgroup and process figures relate, the limits and how to read a result |
| `host-collect.sh` | read-only collector: N samples of `/proc`, cgroup and pressure counters, one `server_info` per sample, and the sysstat history; prints to stdout, writes nothing on the host |
| `swapwatch.py` | reads the collector's text; prints rates per second and per ledger, six reconciliation rows, ten graded checks (OK / WATCH / HIGH / UNKNOWN) |
| `recount.awk`, `compare.sh` | independent awk recount of 26 figures and a figure-by-figure comparison with the tool |
| `selftest.py` | one line per check; inputs are built from a hand-written base; also runs the collector on a made-up `/proc` tree |
| `mutants.py` | error injection: one small fault per run, each must make the self-test fail |
| `refs.tsv`, `check-refs.sh` | the note's references as data, checked against the files at their tags |
| `make-report.sh` | builds `REPORT.md` for a run folder |
| `sample-run/` | one live run on a testnet validator: `collect.txt`, `REPORT.md` and the check outputs |

## Use

```
ssh HOST 'bash -s 16 60' < host-collect.sh > run/collect.txt 2> run/collect.err
python3 swapwatch.py run/collect.txt      # exit 0 OK, 1 WATCH, 2 HIGH, 3 UNKNOWN
bash compare.sh run/collect.txt           # tool against the awk recount
python3 selftest.py && python3 mutants.py && bash check-refs.sh
```

The collector needs `sudo docker inspect` for the container's process id, an
unprivileged `server_info` on 127.0.0.1:5005 for the ledger number, GNU `date`
and sysstat's `sadf`. Arguments: samples, seconds between samples, container name.
It prints no host name, address or key. Python 3 standard library only.

## Limits

Rates are means over the window. Major faults mix swap and file reads. The three
files of a sample are not read at one instant, so reconciliation rows can be off
by a few events. Limits are the note's own (section 3), not kernel constants.
