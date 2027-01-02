## 2. Sampling window and commands

One recorded run on one Post Fiat testnet validator (`postfiatd` 1.0.9 in Docker 29.1.3, Ubuntu, kernel 7.0.0-1018-aws): 16 samples 60 s apart, first sample 2027-01-02 01:34:05 UTC, last 01:49:05 UTC (window 900.000 s; a sample took 35 to 41 ms). Run from a workstation, with the collector sent on standard input and nothing written on the host:

```
ssh HOST 'sudo python3 - 16 60' < host-collect.py > collect.txt 2> collect.err
python3 sockcensus.py sample-run/collect.txt
bash compare.sh sample-run/collect.txt
ssh HOST 'sudo bash -s' < side-checks.sh > side-checks.txt        (once, 01:50:34 UTC)
bash make-report.sh sample-run > sample-run/REPORT.md
```

`collect.err` holds the one line the collector writes to standard error on the host: the SHA-256 of everything it printed. It equals the hash of `collect.txt` as received (section 1). A reader cannot repeat this run; what can be checked is that every figure of this report follows from `collect.txt`, and that `collect.txt` is what the host hashed, which rests on the operator's word.

No restart: the collector asks Docker for the container's start time and restart count before the first and after the last sample. Both lines are in `collect.txt` (lines 2 and 1055) and are equal: `StartedAt=2026-12-03T18:14:35.702681874Z RestartCount=0`. The side check at 01:50:34 UTC shows the same.

Before the recorded run (all read-only, all on the same validator):

* scoping looks at the namespace's listeners, netlink rows and the Docker daemon's descriptors, before and after the task was accepted;
* three trials of two samples 3 s apart (01:27:58, 01:28:56 and 01:33:52 UTC). The task asked for one. The collector was changed after the first (netlink, unix and packet lists added) and after the second (MPTCP sockets added);
* a first recorded run, started 01:29:11 UTC with the second version of the collector and stopped by me after five samples, when a side look showed that the one socket the namespace counter had beyond the list was an MPTCP socket. The run in this folder is the second start, with the final collector (SHA-256 in section 1), which was not changed after it began. The stopped run is not published: it has no hash line from the host.
