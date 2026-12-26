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
