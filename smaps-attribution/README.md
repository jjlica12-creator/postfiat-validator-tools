# smaps-attribution

Where in the process does a node's memory sit?

- **[NOTE.md](NOTE.md)**: how to read `/proc/PID/smaps` and `smaps_rollup` for a postfiatd
  process: the fields, what glibc's arena heaps, large blocks and thread stacks look like,
  how many arenas glibc may make, when memory goes back to the system, and what an operator
  can and cannot conclude. With source references to glibc 2.39, Linux v7.0 and postfiatd
  v1.0.9.
- **`smapsattr.py`**: puts every mapping of a saved smaps file in one class, totals Rss,
  Swap, Private_Dirty and AnonHugePages per class and per arena heap, checks the totals
  against the kernel's own, and compares two snapshots (standard library only).
- **[sample-run/REPORT.md](sample-run/REPORT.md)**: two snapshots of one testnet validator
  16 minutes apart: 89 % of the process in 73 arena heaps, 10 % in nine item slabs, and all
  of the growth between the snapshots in four heaps.

Everything that touches a validator here is read-only: reads of `/proc/PID/smaps`,
`smaps_rollup`, `status` and `environ` (names counted, nothing printed), one `docker inspect`.
Nothing is written, restarted, changed or installed on the host.

## Files

| File | What it is |
| --- | --- |
| `NOTE.md` | The operator note. Written by hand. |
| `refs.tsv` | Every source reference of the note: source, path at the tag, line, text on that line. |
| `check-refs.sh` | Fetches the referenced files at their tags and checks every row of `refs.tsv`. Needs the network. |
| `smapsattr.py` | The tool. |
| `host-snapshot.sh` | Takes one snapshot. Prints to standard output only; reads smaps once. |
| `selftest.py`, `fixture/` | Self-test on two hand-made snapshots; the expected class of every mapping is typed by hand. `fixture/` holds the files it generates. |
| `mutants.py` | Mutation run: one-change copies of the tool, each must fail the self-test. |
| `second-opinion.awk` | Class totals counted a second way in POSIX awk, sharing no code with the tool. |
| `make-report.sh`, `reproduce.sh` | Build the sample report; build it again and compare everything. |
| `sample-run/` | The two snapshots, report, CSV files, outputs of the checks, and the hand-written report sections. |
| `SHA256SUMS` | Checksums of every file in this folder. |

## Use

Take a snapshot (read-only; the script is sent over ssh, nothing is stored on the host):

```sh
ssh VALIDATOR_HOST 'bash -s' < host-snapshot.sh > snap1.txt
```

`CONTAINER=name` picks another Docker container, `PID=n` a process without Docker. A bare copy
of `/proc/PID/smaps` works too, without the checks against `status` and `smaps_rollup`.

Anywhere with Python 3:

```sh
python3 smapsattr.py snap1.txt                       # where the memory sits
python3 smapsattr.py snap1.txt snap2.txt \
    --csv classes.csv --heaps-csv heaps.csv --maps-csv mappings.csv --report REPORT.md
```

Take the second snapshot hours or days after the first when you want to know what grows.
The tool refuses a snapshot whose smaps text does not have the hash the host printed
(exit 3) and any smaps text it cannot read completely (exit 2).

Options: `--binary NAME` (default `postfiatd`), `--cores N` (for a bare smaps file),
`--heap-mb N` (64 on 64-bit glibc), `--guard-max-kb N` (default 64).

## What the classes mean

See "How the tool decides" in the note. In short: `arena_heap` and `arena_reserve` are
glibc's 64 MB heaps and their unused reserve; `arena_heap_mixed` is a mapping a heap shares
with other anonymous memory; `anon_other` is every other anonymous mapping (large blocks);
`main_heap` is `[heap]`; the rest are the program, libraries, files, stacks and kernel pages.
The classes are recognised by shape and are not proof of who made a mapping. The totals are
exact either way.

smaps does not show which heap belongs to which arena, so the tool reports the number of
heaps and the bounds that follow from glibc's arena limit, never an arena count.

## Check it yourself

```sh
sh reproduce.sh              # self-test, report rebuilt and compared, awk second count, references
sh reproduce.sh --mutants    # the same plus the mutation run
sh check-refs.sh             # every source reference against the tagged sources (network)
shasum -a 256 -c SHA256SUMS
```

## Limits

- One node, one process run, two snapshots 16 minutes apart. The sample shows where memory
  is and what moved in those minutes, not a daily rate.
- smaps cannot tell a leak from fragmentation, and cannot name the code that asked for the
  memory.
- glibc references are to upstream 2.39; distribution patches were not compared.
- The published snapshots hold process-local memory addresses and file paths inside the
  container. They hold no keys, tokens, IP addresses or host names.
