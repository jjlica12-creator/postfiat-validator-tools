# get_counts comparison

Written by `countsgrowth.py`. The first snapshot (lowest uptime) is compared with all later ones. Threshold for flat: 5 % of the largest value, at least 0.

## Input

- `sample-run/dec19-get_counts.json`: one `get_counts` answer saved on 2026-12-19 with the default `min_count` (10), from the same node. It is the file `rpc-fieldref/samples/get_counts.json` of this repository, unchanged.
- `sample-run/series.jsonl`: 16 answers one minute apart with `min_count` 0, taken on 2026-12-26 with `host-series.sh`, each with the node process's memory lines from `/proc/PID/status`.
- `sample-run/sysstat-memory.txt`: the memory and swap history the host's sysstat keeps (9 daily files), printed with `host-sysstat.sh`. Host-wide figures, not the node process alone.
- Node: postfiatd 1.0.9 in Docker, a testnet validator on a host with 2 CPUs, 3.8 GB of memory and 8 GB of swap.

| file | bytes | SHA-256 |
| --- | ---: | --- |
| `sample-run/dec19-get_counts.json` | 1373 | `72efecbc0111d771fde740f0abefbb06bc5157c9dc660edc2917dcd05e9ea5c9` |
| `sample-run/series.jsonl` | 30656 | `02d396ed274f8b050fe0b396fc2993e08e91e6308974294034629106eb5da563` |

- snapshots compared: 17 (skipped: 0)
- uptime of first: 1377174 s, of last: 1981717 s, span: 604543 s = 6.997 days
- object: shrinking 4, flat 13, incomplete 19
- event: growing 2, incomplete 1
- cache size: growing 1, flat 4
- SQLite memory: flat 3
- node store total: growing 6
- gauge: flat 5
- setting: flat 3

## One process run?

- Container start time given by the input: 2026-12-03T18:14:35Z.
- 16 of 17 snapshots carry the time they were taken; time minus uptime gives a process start between 2026-12-03T18:14:38Z and 2026-12-03T18:14:39Z (allowed spread 120 s).
- sample-run/dec19-get_counts.json carries no time; its uptime puts it at 2026-12-19T16:47:29Z if it is from the same run (not checked by the tool).

## Counters

### object: live instances of a counted class (goes up and down)

| counter | kind | listed | first | later low | later high | last | change | per day | status |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `ripple::AcceptedLedger` | object | 16/17 | - | 9 | 10 | 10 | - | - | incomplete |
| `ripple::AcceptedLedgerTx` | object | 16/17 | - | 0 | 4 | 4 | - | - | incomplete |
| `ripple::CanonicalTXSet` | object | 16/17 | - | 1 | 1 | 1 | - | - | incomplete |
| `ripple::HashRouter::Entry` | object | 17/17 | 9162 | 8710 | 9029 | 8710 | -452 | -64.6 | flat |
| `ripple::InboundLedger` | object | 17/17 | 22 | 3 | 24 | 22 | 0 | 0 | flat |
| `ripple::InfoSub` | object | 16/17 | - | 0 | 0 | 0 | - | - | incomplete |
| `ripple::Job` | object | 16/17 | - | 1 | 1 | 1 | - | - | incomplete |
| `ripple::Ledger` | object | 17/17 | 30 | 16 | 37 | 26 | -4 | -0.6 | flat |
| `ripple::LedgerHolder` | object | 16/17 | - | 2 | 2 | 2 | - | - | incomplete |
| `ripple::NodeObject` | object | 16/17 | - | 0 | 0 | 0 | - | - | incomplete |
| `ripple::SHAMapAccountStateLeafNode` | object | 17/17 | 1372 | 979 | 5876 | 1011 | -361 | -51.6 | flat |
| `ripple::SHAMapInnerNode` | object | 17/17 | 1088 | 598 | 3843 | 679 | -409 | -58.5 | flat |
| `ripple::SHAMapItem` | object | 17/17 | 1381 | 987 | 5881 | 1019 | -362 | -51.7 | flat |
| `ripple::SHAMapNodeID` | object | 16/17 | - | 0 | 0 | 0 | - | - | incomplete |
| `ripple::SHAMapTxLeafNode` | object | 16/17 | - | 0 | 5 | 2 | - | - | incomplete |
| `ripple::SHAMapTxPlusMetaLeafNode` | object | 16/17 | - | 2 | 7 | 6 | - | - | incomplete |
| `ripple::STAccount` | object | 17/17 | 265 | 223 | 244 | 244 | -21 | -3.0 | shrinking |
| `ripple::STAmount` | object | 17/17 | 268 | 224 | 251 | 251 | -17 | -2.4 | shrinking |
| `ripple::STArray` | object | 16/17 | - | 2 | 8 | 8 | - | - | incomplete |
| `ripple::STBitString<160>` | object | 16/17 | - | 0 | 0 | 0 | - | - | incomplete |
| `ripple::STBitString<256>` | object | 17/17 | 47574 | 36823 | 76456 | 72766 | 25192 | 3600.4 | flat |
| `ripple::STBlob` | object | 17/17 | 31988 | 24778 | 51197 | 48743 | 16755 | 2394.6 | flat |
| `ripple::STInteger<unsigned char>` | object | 16/17 | - | 0 | 0 | 0 | - | - | incomplete |
| `ripple::STInteger<unsigned int>` | object | 17/17 | 48008 | 37242 | 76849 | 73176 | 25168 | 3597.0 | flat |
| `ripple::STInteger<unsigned long>` | object | 17/17 | 15966 | 12320 | 25592 | 24360 | 8394 | 1199.7 | flat |
| `ripple::STInteger<unsigned short>` | object | 17/17 | 139 | 117 | 133 | 132 | -7 | -1.0 | flat |
| `ripple::STLedgerEntry` | object | 16/17 | - | 5 | 10 | 9 | - | - | incomplete |
| `ripple::STObject` | object | 17/17 | 16002 | 12417 | 25613 | 24395 | 8393 | 1199.5 | flat |
| `ripple::STPath` | object | 16/17 | - | 0 | 0 | 0 | - | - | incomplete |
| `ripple::STPathElement` | object | 16/17 | - | 0 | 0 | 0 | - | - | incomplete |
| `ripple::STPathSet` | object | 16/17 | - | 0 | 0 | 0 | - | - | incomplete |
| `ripple::STTx` | object | 17/17 | 131 | 111 | 117 | 117 | -14 | -2.0 | shrinking |
| `ripple::STValidation` | object | 17/17 | 15854 | 12264 | 25480 | 24248 | 8394 | 1199.7 | flat |
| `ripple::STVector256` | object | 16/17 | - | 1 | 1 | 1 | - | - | incomplete |
| `ripple::Transaction` | object | 17/17 | 130 | 110 | 115 | 113 | -17 | -2.4 | shrinking |
| `ripple::TransactionAcquire` | object | 16/17 | - | 0 | 0 | 0 | - | - | incomplete |
| `(all counted classes together)` | object | 17/17 | 189380 | 150350 | 293664 | 280056 | 90676 | 12959.2 | flat |

### event: tally of events since start (only goes up)

| counter | kind | listed | first | later low | later high | last | change | per day | status |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `CachedView::hit` | event | 17/17 | 2042398 | 2854882 | 2855934 | 2855934 | 813536 | 116268.8 | growing |
| `CachedView::hitExpired` | event | 16/17 | - | 0 | 0 | 0 | - | - | incomplete |
| `CachedView::miss` | event | 17/17 | 415141 | 524794 | 524934 | 524934 | 109793 | 15691.4 | growing |

### cache size: entries in a cache or queue right now

| counter | kind | listed | first | later low | later high | last | change | per day | status |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `AL_size` | cache size | 17/17 | 7 | 9 | 10 | 10 | 3 | 0.4 | growing |
| `fullbelow_size` | cache size | 17/17 | 2322 | 1857 | 3895 | 3895 | 1573 | 224.8 | flat |
| `read_queue` | cache size | 17/17 | 0 | 0 | 0 | 0 | 0 | 0 | flat |
| `treenode_cache_size` | cache size | 17/17 | 137 | 72 | 1386 | 184 | 47 | 6.7 | flat |
| `treenode_track_size` | cache size | 17/17 | 2437 | 1550 | 9701 | 1673 | -764 | -109.2 | flat |

### SQLite memory: kilobytes of memory SQLite has in use (not file sizes)

| counter | kind | listed | first | later low | later high | last | change | per day | status |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `dbKBLedger` | SQLite memory | 17/17 | 476 | 476 | 476 | 476 | 0 | 0 | flat |
| `dbKBTotal` | SQLite memory | 17/17 | 2602 | 2602 | 2602 | 2602 | 0 | 0 | flat |
| `dbKBTransaction` | SQLite memory | 17/17 | 1560 | 1560 | 1560 | 1560 | 0 | 0 | flat |

### node store total: node store total since start (only goes up)

| counter | kind | listed | first | later low | later high | last | change | per day | status |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `node_read_bytes` | node store total | 17/17 | 528320297 | 1907961462 | 1921461086 | 1921461086 | 1393140789 | 199104719.1 | growing |
| `node_reads_duration_us` | node store total | 17/17 | 248036004 | 352699924 | 352894057 | 352894057 | 104858053 | 14986090.0 | growing |
| `node_reads_hit` | node store total | 17/17 | 29040379 | 41367457 | 41396815 | 41396815 | 12356436 | 1765955.6 | growing |
| `node_reads_total` | node store total | 17/17 | 37509450 | 53286832 | 53321017 | 53321017 | 15811567 | 2259755.5 | growing |
| `node_writes` | node store total | 17/17 | 7832067 | 10831549 | 10835703 | 10835703 | 3003636 | 429273.3 | growing |
| `node_written_bytes` | node store total | 17/17 | 9383349923 | 13254008901 | 13259462621 | 13259462621 | 3876112698 | 553965784.2 | growing |

### gauge: rate or ratio right now

| counter | kind | listed | first | later low | later high | last | change | per day | status |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `AL_hit_rate` | gauge | 17/17 | 49.9902 | 49.9931 | 49.9931 | 49.9931 | 0.0029 | 0.0004 | flat |
| `SLE_hit_rate` | gauge | 17/17 | 0.9006 | 0.9095 | 0.9095 | 0.9095 | 0.0089 | 0.0013 | flat |
| `historical_perminute` | gauge | 17/17 | 0 | 0 | 0 | 0 | 0 | 0 | flat |
| `ledger_hit_rate` | gauge | 17/17 | 77.9748 | 77.9183 | 77.9227 | 77.9226 | -0.0522 | -0.0075 | flat |
| `write_load` | gauge | 17/17 | 0 | 0 | 0 | 0 | 0 | 0 | flat |

### setting: thread counts and settings

| counter | kind | listed | first | later low | later high | last | change | per day | status |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `read_request_bundle` | setting | 17/17 | 4 | 4 | 4 | 4 | 0 | 0 | flat |
| `read_threads_running` | setting | 17/17 | 0 | 0 | 0 | 0 | 0 | 0 | flat |
| `read_threads_total` | setting | 17/17 | 4 | 4 | 4 | 4 | 0 | 0 | flat |

## Process memory in the snapshots that carry it

16 snapshots over 901 s. Values in kB from /proc/PID/status. A per-day figure from a span this short is an extrapolation.

| counter | kind | listed | first | later low | later high | last | change | per day | status |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `VmSize` | process memory (kB) | 16/16 | 5590580 | 5590580 | 5590580 | 5590580 | 0 | 0 | flat |
| `VmHWM` | process memory (kB) | 16/16 | 2591968 | 2591968 | 2591968 | 2591968 | 0 | 0 | flat |
| `VmRSS` | process memory (kB) | 16/16 | 1298388 | 1298480 | 1300776 | 1300776 | 2388 | 228993.6 | flat |
| `RssAnon` | process memory (kB) | 16/16 | 1286652 | 1286744 | 1289040 | 1289040 | 2388 | 228993.6 | flat |
| `RssFile` | process memory (kB) | 16/16 | 11736 | 11736 | 11736 | 11736 | 0 | 0 | flat |
| `VmData` | process memory (kB) | 16/16 | 5284712 | 5284712 | 5285440 | 5285440 | 728 | 69810.4 | flat |
| `VmSwap` | process memory (kB) | 16/16 | 3237576 | 3237356 | 3237576 | 3237356 | -220 | -21096.6 | flat |
| `VmRSS+VmSwap` | process memory (kB) | 16/16 | 4535964 | 4536056 | 4538132 | 4538132 | 2168 | 207897.0 | flat |

## Host memory history (sysstat)

Day means in kB, UTC days; n = ten-minute samples in the day. Lines not understood: 0.

| day | n | kbcommit | kbmemused | kbavail | swap n | kbswpused |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2026-12-18 | 143 | 5719960 | 2312689 | 1199273 | 143 | 1204628 |
| 2026-12-19 | 143 | 5733538 | 1819410 | 1693048 | 143 | 1859286 |
| 2026-12-20 | 143 | 5833453 | 1507458 | 2005206 | 143 | 2358412 |
| 2026-12-21 | 143 | 6047507 | 1479528 | 2032569 | 143 | 2575526 |
| 2026-12-22 | 143 | 6210549 | 1640476 | 1871159 | 143 | 2588991 |
| 2026-12-23 | 143 | 6527299 | 1517415 | 1994172 | 143 | 2919665 |
| 2026-12-24 | 143 | 6622828 | 1536806 | 1976356 | 143 | 3077076 |
| 2026-12-25 | 143 | 6839648 | 1554450 | 1963247 | 143 | 3229130 |
| 2026-12-26 | 97 | 7011637 | 1591227 | 1919304 | 97 | 3324898 |

- `kbcommit`, first to last full day (2026-12-18 to 2026-12-25, 7 days): 1119688 kB, 159955 kB per day
- `kbswpused`, first to last full day (2026-12-18 to 2026-12-25, 7 days): 2024503 kB, 289215 kB per day
- `kbmemused`, first to last full day (2026-12-18 to 2026-12-25, 7 days): -758238 kB, -108320 kB per day

## What this run says

**`get_counts` does not explain the memory growth of this node.** Between 2026-12-19 and
2026-12-26 the memory committed on the host rose by about 1.1 GB, while no counted class, no
cache size and no SQLite memory figure of the node rose beyond the range it swings through
within 15 minutes.

The memory side (host and process):

1. The host's committed memory (`kbcommit`, day means) rose every day, from 5,719,960 kB on
   Dec 18 to 6,839,648 kB on Dec 25: 1,119,688 kB in 7 days, 159,955 kB a day. Swap in use rose
   by 2,024,503 kB over the same days while memory in use fell by 758,238 kB. These are
   host-wide figures. The node accounts for nearly all of the swap: at 16:10 UTC today the
   host had 3,386,468 kB of swap in use, and at 16:28 UTC the node process alone had
   3,237,576 kB swapped out.
2. The node process itself, today: resident plus swapped memory went from 4,535,964 kB to
   4,538,132 kB during the 15 minutes of the series (901 s). It rose in each of the 15 steps
   and never fell. That is 2,168 kB in 15 minutes; stretched to a day it would be about
   208,000 kB, the same order as the host's 160,000 kB a day, but 15 minutes is too short to
   call that a rate.

The `get_counts` side:

3. No counted class is `growing`. Of 36 classes, 13 are flat, 4 are slightly lower than on
   Dec 19 (`STAccount`, `STAmount`, `STTx`, `Transaction`, each by fewer than 25 objects) and
   19 cannot be compared, because the Dec 19 answer was taken with the default `min_count` and
   lists only classes with at least 10 objects. All 19 have 10 objects or fewer today.
4. All counted classes together: 189,380 objects on Dec 19; between 150,350 and 293,664 during
   today's 15 minutes. The old value lies inside today's range.
5. The counters swing a lot by themselves. `ripple::STValidation` climbed by about 1,120 a
   minute from 22,193 to 25,480, dropped to 12,264 within one minute, and climbed again to
   24,248: a saw-tooth, as a cache that is trimmed from time to time would show. Validations
   and the fields they are made of (`STObject`, `STBitString<256>`, `STBlob`,
   `STInteger<unsigned int>`, `STInteger<unsigned long>`) are 267,688 of the 280,056 counted
   objects in the last sample, 95.6 %. This is why one answer, or two answers a week apart,
   cannot be read without a series.
6. Cache sizes: `treenode_track_size` moved between 1,550 and 9,701 within the series and was
   2,437 on Dec 19; `fullbelow_size` and `treenode_cache_size` likewise lie inside today's
   range. `AL_size` is marked `growing` because it was 7 and is now 9 to 10; that is three
   cache entries.
7. SQLite memory is unchanged to the kilobyte: `dbKBTotal` 2,602, `dbKBLedger` 476,
   `dbKBTransaction` 1,560 in all 17 answers. (These are memory figures, not file sizes; see
   `NOTE.md`.) SQLite holds about 2.6 MB of a process of about 4.5 GB.
8. The eight counters marked `growing` besides `AL_size` are totals that can only rise: two
   read tallies of the ledger-entry cache and six node store totals. They describe work done
   (for example 429,273 node store writes a day), not memory held.

What that rules out, and what it does not:

- **Ruled out, as far as counts can:** a rising number of ledgers, transactions, validations,
  tree nodes, hash-router entries, jobs or subscriptions held in memory; growing tree-node,
  full-below or accepted-ledger caches; growing SQLite memory.
- **A size check on that:** even if one compared the highest moment today (293,664 objects)
  with the single moment on Dec 19 (189,380), the 104,284 extra objects would have to average
  about 11 kB each to make up 1,119,688 kB. That comparison overstates the difference, since
  the Dec 19 value is one point of the same saw-tooth.
- **Not ruled out:** counted objects that became larger without becoming more numerous
  (`get_counts` has no sizes), memory held by classes that are not counted, and memory the
  process holds without using it. `get_counts` cannot separate these. Telling them apart needs
  another instrument, such as the mappings of the process in `/proc/PID/smaps` or a heap
  profile, which this run did not take.

Limits of this run:

- One old answer and one 15-minute series: this shows where the old answer lies relative to
  today's swing. It is not a trend, and a slow rise smaller than the swing would not show.
- The Dec 19 answer carries no time of its own. Its uptime (15 days, 22 hours, 32 minutes,
  54 seconds) places it at 2026-12-19 16:47:29 UTC if it is from this process run; the commit
  that added the file to this repository was made at 16:52:01 UTC that day, and the container
  has run since 2026-12-03 18:14:35 UTC with a restart count of 0. I take it as the same run on
  that basis.
- The host figures cover all processes; the process figures cover 15 minutes. Neither is a
  week-long record of the node process alone.

## How the input was taken (read-only)

Claude Code ran these commands under the operator's direction, from the operator's computer
through ssh. `VALIDATOR_HOST` stands for the ssh name of the host. Both scripts print to
standard output only; the files were written on the operator's computer.

**The series** (2026-12-26 16:28:14 to 16:43:15 UTC):

```
ssh VALIDATOR_HOST sh -s -- 16 60 postfiatd < host-series.sh > sample-run/series.jsonl
```

17 lines: one line of container facts from `docker inspect`, then 16 samples. Per sample the
script runs one `docker exec postfiatd curl` to the node's own admin port with
`{"method":"get_counts","params":[{"min_count":0}]}` and one read of `/proc/PID/status`.
First line, as written:

```
{"meta":{"started_at":"2026-12-03T18:14:35.702681874Z","restart_count":0,"samples":16,"gap_s":60}}
```

Start of the first and of the last sample:

```
{"taken_utc":"2026-12-26T16:28:14Z","process_kB":{"VmSize":5590580,"VmHWM":2591968,"VmRSS":1298388,"RssAnon":1286652,"RssFile":11736,"VmData":5284712,"VmSwap":3237576,"Threads":23},"response":{"result":{...
{"taken_utc":"2026-12-26T16:43:15Z","process_kB":{"VmSize":5590580,"VmHWM":2591968,"VmRSS":1300776,"RssAnon":1289040,"RssFile":11736,"VmData":5285440,"VmSwap":3237356,"Threads":23},"response":{"result":{...
```

Two things about this run that the published script no longer does:

- A first series (16:12:31 to 16:27:33 UTC, 16 samples) was thrown away. The node's answer
  ends with a line feed, a carriage return and a line feed, and the first version of the
  script kept part of that, so each sample came out as two lines. I added `tr -d '\r\n'` to
  the script and took the series again. The discarded samples showed the same picture
  (`STValidation` between 11,424 and 24,636) and are not used anywhere in this report. One
  more `get_counts` call was made at about 16:26 UTC to look at the last bytes of the answer.
- The second run ended with exit status 1 although all 17 lines were written: the last test of
  the loop (`[ "$i" -lt "$N" ] && sleep`) is false after the last sample. The published script
  uses `if` there. Its output is the same.

**The sysstat history** (2026-12-26, about 16:12 UTC):

```
ssh VALIDATOR_HOST sh -s < host-sysstat.sh > sample-run/sysstat-memory.txt
```

2,518 lines, 18 blocks (memory and swap for the 9 daily files `sa18` to `sa26`). The script
cuts off the first column of `sadf -d`, the host name. First lines:

```
== sa18 memory
interval;timestamp;kbmemfree;kbavail;kbmemused;%memused;kbbuffers;kbcached;kbcommit;%commit;kbactive;kbinact;kbdirty
600;2026-12-18 00:10:17 UTC;226780;1287948;2224040;56.68;73016;1048360;5675800;46.10;1340712;1837220;772
```

**The Dec 19 answer** was not taken today. It is `rpc-fieldref/samples/get_counts.json` of
this repository, added by commit `3b1983e` on 2026-12-19, copied unchanged (both files have
SHA-256 `72efecbc0111d771fde740f0abefbb06bc5157c9dc660edc2917dcd05e9ea5c9`).

**Looks before the task** (16:09 to 16:12 UTC, to see whether the question was worth asking):
two `get_counts` calls (one with `min_count` 0, one default), one read of `/proc/PID/status`,
`sar -r` on two daily files, `free -m`, and, while choosing a topic, a listing of the log
folder and several counting passes over an older rotated log file. None of their output is
used in this report.

**After the series** (16:45:05 UTC), to confirm the node was not disturbed:

```
sudo docker inspect -f 'StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}} Status={{.State.Status}}' postfiatd
StartedAt=2026-12-03T18:14:35.702681874Z RestartCount=0 Status=running
```

and the host's own read-only health report (four of its 17 lines):

```
[PASS] restarts                   up 550.5 h since 2026-12-03 18:14 UTC, docker restarts=0
[PASS] server state               proposing for 550.5 h
[PASS] recent errors (1 h)        FTL=0, ERR=0 (+0 peer-connection, +0 missing-node), WRN=1
OVERALL: PASS  (17 pass, 0 warn, 0 fail)
```

Nothing was written, installed, restarted or reconfigured on the host, and no configuration
file, key, token or environment file was read. The published files contain counts, sizes and
times only: no host name, address, key or account.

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
