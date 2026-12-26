## Checks

**Source references.** `sh check-refs.sh` fetched the 44 referenced files at tag `v1.0.9` and
compared every row of `refs.tsv` (output in `sample-run/check-refs.txt`); last line:

```
105 references checked, 0 problems
```

All 105 are cited in `NOTE.md` and `NOTE.md` cites no other (`reproduce.sh` checks this).

**Self-test.** `python3 selftest.py` (output in `sample-run/selftest.txt`); last line:

```
298 checks, 0 failed
```

Its first run had 278 checks and 5 failures. All five were mistakes in my hand-typed
expectations, none in the tool: one threshold case, the byte sizes of the two fixture files
(I had not counted them), one count of statuses with the threshold at 0, and a check that
followed from the file sizes.

**Mutation run.** `python3 mutants.py` (output in `sample-run/mutants.txt`); last line:

```
139 mutants, 139 caught, 0 survived, 0 not applied
```

Its first run, right after the self-test passed, had 142 mutants and 18 survivors. Fifteen
were real gaps in the self-test, now closed with 18 more checks: class names that do not start
with `ripple::`, line numbers after blank lines, two different container start times, the
order of the start-time range, four cases where one of the three values that set the
threshold was not tested alone, a sysstat block of an unknown kind, a day one sample short of
full, the per-day divisor, the same-run lines of the report, empty kinds in the report, two
sections in a row, and the order of the sysstat lines. Three changed nothing that can be seen
in any output and were taken out of the list (named at the top of `mutants.py`).

**Second count.** `awk -f second-opinion.awk` over the same two input files, sharing no code
with the tool (output in `sample-run/awk-counts.txt`):

```
samples in the series: 16
uptime of the old answer: 1377174 s, of the first sample: 1980816 s, of the last sample: 1981717 s
span old answer to last sample: 604543 s
ripple::STValidation,15854,12264,25480,24248,8394
ripple::Ledger,30,16,37,26,-4
ripple::SHAMapInnerNode,1088,598,3843,679,-409
ripple::STBlob,31988,24778,51197,48743,16755
ripple::HashRouter::Entry,9162,8710,9029,8710,-452
CachedView::hit,2042398,2854882,2855934,2855934,813536
AL_size,7,9,10,10,3
treenode_cache_size,137,72,1386,184,47
treenode_track_size,2437,1550,9701,1673,-764
fullbelow_size,2322,1857,3895,3895,1573
dbKBTotal,2602,2602,2602,2602,0
dbKBLedger,476,476,476,476,0
dbKBTransaction,1560,1560,1560,1560,0
node_writes,7832067,10831549,10835703,10835703,3003636
node_written_bytes,9383349923,13254008901,13259462621,13259462621,3876112698
(all counted classes together),189380,150350,293664,280056,90676
VmRSS,1298388,1298480,1300776,1300776,2388
VmSwap,3237576,3237356,3237576,3237356,-220
VmData,5284712,5284712,5285440,5285440,728
VmRSS+VmSwap,4535964,4536056,4538132,4538132,2168
```

The columns are name, first, later low, later high, last, change. `reproduce.sh` compares
these 20 rows with the same columns of `counters.csv`, and the nine sysstat day rows of
`second-opinion-sysstat.awk` (`sample-run/awk-sysstat.txt`) with the table above.

**Everything again from the saved input.** `sh reproduce.sh --mutants`:

```
== self-test
298 checks, 0 failed
same      selftest.txt
== mutation run
139 mutants, 139 caught, 0 survived, 0 not applied
same      mutants.txt
== report from the saved input
same      REPORT.md
same      counters.csv
same      tool-output.txt
== second count with awk
same      awk-counts.txt
20 rows equal between awk and the tool
same      awk-sysstat.txt
9 sysstat day rows from awk looked up in the report
== references written in NOTE.md
105 cited in NOTE.md, 105 rows in refs.tsv
cited but not in refs.tsv: 0, in refs.tsv but not cited: 0
== result: 0 problems
```

**Checksums.** `SHA256SUMS` in the tool folder lists every file of the folder;
`shasum -a 256 -c SHA256SUMS` checks them. The two input files are also hashed in the table
at the top of this report.
