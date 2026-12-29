# file-writes

Which files does a postfiatd node write, and how much of its disk writing
shows up as file growth? A short operator note with checked kernel, postfiatd,
NuDB and SQLite references, a read-only collector, and a small tool that turns
the samples into per-file figures and reconciles them with the process's write
counters. It continues `../thread-io`, which says which thread writes but not
which file.

| File | What it is |
| --- | --- |
| `NOTE.md` | what `/proc/PID/fd`, `fdinfo` and `stat` can and cannot tell about writes; how postfiatd 1.0.9 writes its log, its SQLite databases and WAL files and its NuDB data, key and log files; how the tool counts and grades; what an operator can take from it; limits |
| `refs.tsv`, `check-refs.sh` | the note's 64 references as data (tag, repository, path, line, text), checked against the files at their tags (Linux v7.0, postfiatd v1.0.9, NuDB 2.0.9, SQLite 3.49.1) |
| `host-collect.sh` | read-only collector: N samples of `/proc/PID/io` and of every open descriptor (target, flags, position, device, inode, size, allocated blocks), plus the validated ledger number; prints to stdout, writes nothing on the host |
| `filewrites.py` | reads the collector's text; prints one line per file (growth, shrinkage, net, allocation, position change, per ledger, share), totals per kind, the process counters, the reconciliation of growth with `write_bytes`, files opened, closed or replaced, and eight graded checks of the measurement |
| `recount.awk`, `compare.sh` | independent awk recount and a figure-by-figure comparison with the tool |
| `fixtures/` | `base.txt`, a hand-written three-sample input (a WAL that grows and is cut, a store that is opened, files closed, replaced and transient, a path with a space), and `EXPECTED.md`, the hand working |
| `selftest.py` | one line per check with the expected value; also runs the collector on a made-up `/proc` tree |
| `mutants.py` | error injection: one small fault per run in the tool or the collector, each must make the self-test fail |
| `make-report.sh` | builds `REPORT.md` for a run folder |
| `sample-run/` | one live 15-minute run on a testnet validator: `collect.txt`, `REPORT.md` and the complete check outputs |

## Use

```
ssh HOST 'sudo bash -s 16 60' < host-collect.sh > run/collect.txt 2> run/collect.err
python3 filewrites.py run/collect.txt     # exit 0 OK, 1 WATCH, 3 UNKNOWN
bash compare.sh run/collect.txt           # tool against the awk recount
bash make-report.sh run > run/REPORT.md
```

The collector must run as root (or as the user the node runs as), because the
kernel shows the descriptor links and the `io` file to nobody else. It asks
Docker for the container's process id and start time, makes an unprivileged
`server_info` call on 127.0.0.1:5005 for the ledger number, and needs GNU
`date`. Arguments: samples, seconds between samples, container name. It prints
paths as the process sees them, no host name, address or key. The `ROOT=` and
`PID=` switches exist for the self-test. Python 3 standard library only;
`check-refs.sh` needs `curl`.

## Check it yourself

From a fresh clone, in this folder (no validator needed):

```
python3 selftest.py | tail -n 1                      # checks=266 passed=266 failed=0
python3 mutants.py | tail -n 1                       # mutants=149 killed=149 survived=0 (a few minutes)
bash check-refs.sh | tail -n 1                       # refs=64 ok=64 failed=0
python3 filewrites.py sample-run/collect.txt | diff - sample-run/tool-output.txt && echo same
bash compare.sh sample-run/collect.txt | tail -n 1   # figures=73 mismatches=0
shasum -a 256 -c SHA256SUMS
```

## Limits

File growth is a lower bound of writing: pages rewritten in place do not
change a size. Sizes are sampled, so growth and a cut between two samples
cancel out. A file is followed only while the process has it open. The grades
are about the measurement, not about whether the amount of writing is healthy.
The sample run is one node and 15 minutes.
