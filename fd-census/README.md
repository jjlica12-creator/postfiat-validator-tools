# fd-census

How many file descriptors does a running postfiatd node hold, what are they,
how far is the node from its open-files limit, and how much do they change
over a short window? A short operator note with checked kernel and postfiatd
references, a read-only collector, and a small tool that counts descriptors
per kind, sets the peak against the soft limit, finds descriptors opened and
closed between samples, compares sockets with the peer count, and grades the
result. Neighbours: `../file-writes` and `../page-cache` (which files are
written or cached), `../peer-tcp` (TCP state per peer connection),
`../netstack-audit` (the network namespace).

| File | What it is |
| --- | --- |
| `NOTE.md` | what `/proc/PID/fd`, `fdinfo` and `limits` show; how the soft and hard limit apply; what the node does about its limit at start; where a container's limit comes from; how the tool counts and grades; what it cannot tell |
| `refs.tsv`, `check-refs.sh` | the note's 68 references as data (tag, repository, path, line, text), checked against the files at Linux v7.0 and postfiatd v1.0.9 |
| `host-collect.sh` | read-only collector: N samples of every descriptor (number, kind, id, flags, file name only), the epoll registrations, the limits, `file-nr`, the namespace's sockets (inode, type, state) and the ledger number and peer count; prints to stdout, writes nothing on the host |
| `fdcensus.py` | reads the collector's text; prints counts per kind, headroom, file names, descriptors opened and closed per interval, sockets against peers and against the socket list, epoll figures, the host's table and eleven graded checks with their limits |
| `recount.awk`, `compare.sh` | independent awk recount and a figure-by-figure comparison with the tool |
| `fixtures/` | `base.txt` (four samples: descriptors that stay, close, open, and a number that is reused) and `mini.txt` (two samples with most inputs missing), the expected output typed by hand (`*.expected.txt`) and `EXPECTED.md`, the hand working |
| `selftest.py` | one line per check with the expected value; also runs the collector on a made-up `/proc` tree, with and without its inputs |
| `mutants.py` | error injection: one small fault per run in the tool, the collector, the recount or the comparison; each must make the self-test fail |
| `make-report.sh` | builds `REPORT.md` for a run folder, including the raw first and last sample lines and the arithmetic |
| `sample-run/` | one live 15-minute run on a testnet validator: `collect.txt`, `REPORT.md`, `limit-origin.txt` and the complete check outputs |

## Use

```
ssh HOST 'sudo bash -s 16 60' < host-collect.sh > run/collect.txt 2> run/collect.err
python3 fdcensus.py run/collect.txt       # exit 0 OK, 1 WARN, 2 UNKNOWN, 3 no samples
bash compare.sh run/collect.txt           # tool against the awk recount
bash make-report.sh run > run/REPORT.md
```

The collector needs root, because the descriptors of another user's process
cannot be listed otherwise. It asks Docker for the container's process id,
start time and restart count, runs `ss` inside the node's network namespace
with `nsenter`, makes one unprivileged `server_info` call on 127.0.0.1:5005
per sample, and needs GNU `date`. Arguments: samples, seconds between
samples, container name. It prints no address, port, host name, key or
directory: sockets are an inode, a type and a state; files are the last path
component. The `ROOT=` and `PID=` switches exist for the self-test. Python 3
standard library only; `check-refs.sh` needs `curl`.

If an input is missing (no `ss`, no readable `fdinfo`, no limits line) the
collector says `missing` on that line and the check that needs it is graded
UNKNOWN.

## Check it yourself

From a fresh clone, in this folder (no validator needed):

```
python3 selftest.py | tail -n 1                      # checks=768 passed=768 failed=0
python3 mutants.py | tail -n 1                       # mutants=172 found=172 survived=0 not_applied=0 (a few minutes)
bash check-refs.sh | tail -n 1                       # refs=68 ok=68 failed=0
python3 fdcensus.py sample-run/collect.txt | diff - sample-run/tool-output.txt && echo same
bash compare.sh sample-run/collect.txt | tail -n 1   # figures=110 mismatches=0
shasum -a 256 -c SHA256SUMS
```

## Limits

Sampled once a minute, so a descriptor opened and closed inside an interval,
and any short peak, is not seen. Addresses are not collected, so a socket is
not tied to a peer. The grading limits (50 % of the soft limit, a rise of 8,
a span of 4, an allowance of 2 for changes while a sample is read) are working
values. The sample run is one quiet window on one node. See `NOTE.md`
section 6 and the report's section 7.
