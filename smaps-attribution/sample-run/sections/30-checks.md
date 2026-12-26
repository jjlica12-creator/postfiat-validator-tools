## Checks

**Self-test** (`python3 selftest.py`): two hand-made snapshots, 71 and 69 mappings, the
expected class of every mapping typed by hand, totals summed in the test from that table and
several also written out as plain numbers. Final result:

```
280 checks, 0 failed
```

How it got there, in order. First run: 214 checks, 11 failed. All 11 were my own typed
expectations (two totals I had added up wrongly, six figures that follow from them, two
percentages, one line number); the tool's output was right each time and the tool was not
changed. After the first mutation run I added 28 mappings and 62 checks; that run had one
failure, again my expectation (the last line of the report). The two mappings and four checks
added after the second mutation run passed at once.

**Mutation run** (`python3 mutants.py`): copies of the tool with one small change each; the
self-test must fail on every copy. Final result:

```
159 mutants, 159 caught, 0 survived, 0 not applied
```

First run: 158 mutants, 131 caught, 27 survived. The survivors were real gaps in the
fixture (for example: a heap directly behind a full heap, a heap whose two mappings start
below its base, a mapping behind a heap's small reserve that must not count as a thread
stack, a hole between a guard and the mapping behind it, a program name that only starts
like the node's). Second run, after extending the fixture: 160 mutants, 155 caught, 5
survived. Third run: all caught. Three conditions in the tool turned out to be unable to
change any result and were removed instead of tested (two in the walk back from a heap's
reserve, one in the full-heap rule); their mutants left the list, which is why the count
moved from 158 to 160 to 159.

**Source references** (`sh check-refs.sh`): every reference of NOTE.md against the tagged
sources, with the SHA-256 of each fetched file:

```
81b608d7eff41299a50f0b6e265d2bd6860f95f324fde89826ea2841062cf1bb  glibc malloc/arena.c
5c2e41a83c1c4d1ddaaad761088b93469110a79067ba6485eb594a0423048663  glibc malloc/malloc.c
558ed8a632e4dd04497017674a3207473b551e3933077a70c4afd999380498cf  glibc nptl/allocatestack.c
c096ca45f90376987b2a2c7bd25dad4ebaf17ac0ce37e1af2c6d139bd11981bf  linux Documentation/filesystems/proc.rst
dac28bb4d5980820d03d1937d0980d322e1fa686378c64a4b326f668d6fd397b  postfiatd Dockerfile
2d467679b38c3dc21b4de6ee16fe17b20feb16dfaa3fa0b5ed0b46a3b1376c93  postfiatd cmake/RippledInterface.cmake
3b5ed94a589d078eb2a6bae30f0f0b3213159d6f18b7d20d1ee7b5cf0fda1076  postfiatd cmake/RippledSettings.cmake
3f206ee09efe05dc15a82478e24c334d506b744a5a0675e637947acdcda790a7  postfiatd conanfile.py
92c05f5d2fb392396032036f590fb71349561fbe0695b57e4cfeabbe3c471343  postfiatd include/xrpl/basics/SlabAllocator.h
4329cbc338ade31f31a00942e336d9674f46e2b0364cd72a7e2bc04182f6f7d2  postfiatd src/xrpld/shamap/SHAMapItem.h
51 references checked, 0 problems
```

All rows were right on the first run. Each line number was printed with `grep -n` or `sed -n`
from the tagged file before it was written down.

**Second count with awk** (`awk -f second-opinion.awk`): the class totals of both snapshots
from a separate POSIX awk program. Columns: snapshot, class, mappings, Size, Rss, Pss,
Private_Dirty, Swap, AnonHugePages, Rss+Swap (kB).

```
1,binary,5,50984,10580,10580,380,340,0,10920
1,library,25,5956,1544,1218,88,20,0,1564
1,file_shared,3,1528,88,88,32,0,0,88
1,file_other,0,0,0,0,0,0,0,0
1,file_bss,4,456,204,204,200,212,0,416
1,main_heap,1,50668,2328,2328,2316,1560,0,3888
1,arena_heap,71,4495420,1270284,1270284,1236724,2792636,0,4062920
1,arena_heap_mixed,2,100580,2868,2868,2868,2444,0,5312
1,arena_reserve,54,192224,0,0,0,0,0,0
1,thread_stack,25,204800,336,336,336,32,0,368
1,stack_guard,25,100,0,0,0,0,0,0
1,anon_named,1,64,4,4,4,0,0,4
1,anon_other,23,487636,34740,34740,34740,438588,32768,473328
1,anon_noaccess,0,0,0,0,0,0,0,0
1,main_stack,1,132,8,8,4,48,0,56
1,kernel,4,36,8,0,0,0,0,8
2,binary,5,50984,10580,10580,380,340,0,10920
2,library,25,5956,1544,1218,88,20,0,1564
2,file_shared,3,1528,88,88,40,0,0,88
2,file_other,0,0,0,0,0,0,0,0
2,file_bss,4,456,204,204,200,212,0,416
2,main_heap,1,50668,2332,2332,2320,1560,0,3892
2,arena_heap,71,4496860,1272032,1272032,1238432,2792548,0,4064580
2,arena_heap_mixed,2,100580,2868,2868,2868,2444,0,5312
2,arena_reserve,54,190784,0,0,0,0,0,0
2,thread_stack,25,204800,336,336,336,32,0,368
2,stack_guard,25,100,0,0,0,0,0,0
2,anon_named,1,64,4,4,4,0,0,4
2,anon_other,23,487636,34740,34740,34740,438588,32768,473328
2,anon_noaccess,0,0,0,0,0,0,0,0
2,main_stack,1,132,8,8,4,48,0,56
2,kernel,4,36,8,0,0,0,0,8
```

These 32 rows are byte for byte the rows of `classes.csv` (`reproduce.sh` compares them, and
does the same on the three fixture files). They agreed on the first comparison. The awk
program follows the same written rules as the tool, so it is a second implementation and a
second sum, not a second opinion on the rules themselves.

**Validator health after the second snapshot** (`postfiat-health-report`, read-only; the
validator key and a loopback address are replaced in this copy):

```
postfiat-health-report  2026-12-26 19:50:06 UTC
[PASS] container                  status=running
[PASS] restart policy             unless-stopped
[PASS] restarts                   up 553.6 h since 2026-12-03 18:14 UTC, docker restarts=0
[PASS] version                    1.0.9 (newest seen in last scoring round: 1.0.9)
[PASS] server state               proposing for 553.6 h
[PASS] validator key              (key removed) (matches expected)
[PASS] peers                      21
[PASS] ledger freshness           validated ledger 9249325 age 1 s
[PASS] amendment blocked          False
[PASS] consensus                  last close: 24 proposers (quorum 17), converged in 2.001 s
[PASS] load factor                1
[PASS] validator list (UNL file)  status=active, expires in 495 days
[PASS] Dynamic UNL                on current UNL (25 seats)
[PASS] agreement                  last full day 100.000%, 30-day mean 99.893% over 30 days
[PASS] recent errors (1 h)        FTL=0, ERR=0 (+0 peer-connection, +0 missing-node), WRN=0
[PASS] admin ports                only 2559 public; admin ports on loopback
[PASS] disk                       73% free (60 GB)
OVERALL: PASS  (17 pass, 0 warn, 0 fail)
```
