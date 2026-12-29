## 5. Findings

All figures are from section 3. MB and GB are decimal (1 MB = 1,000,000 bytes).

**The window (900.708 s, 299 validated ledgers, 16 samples).**

| Figure | Value |
| --- | --- |
| Bytes sent to storage (`write_bytes`) | 35,569,664 = 118,962.1 per ledger, 39,491 per second, about 3.41 GB a day |
| Bytes passed to write calls (`wchar`) | 33,044,413 in 44,183 calls (147.8 calls per ledger) |
| Bytes fetched from storage (`read_bytes`) | 0 |
| Bytes asked for by read calls (`rchar`) | 281,939,636 in 88,180 calls, all served from memory |
| `cancelled_write_bytes` | 0 |

**Who wrote (share of the process `write_bytes`).**

| Threads | write_bytes | Share | Per ledger |
| --- | --- | --- | --- |
| NuDB writer thread born in the run (`SHAMapStore`, id 1139342) | 11,333,632 | 31.86 % | 37,905.1 |
| NuDB writer thread that was writable until the rotation (`SHAMapStore`, id 1135047) | 11,186,176 | 31.45 % | 37,412.0 |
| Four `JobQueue` workers together | 11,411,456 | 32.08 % | 38,165.4 |
| Long-lived `SHAMapStore` thread (id 1487) | 1,589,248 | 4.47 % | 5,315.2 |
| `io svc #0` (two threads) | 49,152 | 0.14 % | 164.4 |
| The other 15 threads (one is the writer thread that exited) | 0 | 0.00 % | 0.0 |

The two NuDB writer threads together: 22,519,808 bytes, 63.31 %.

**Who read (`rchar`; nothing reached the disk).** The long-lived `SHAMapStore`
thread 192,499,555 (68.28 %), the four `JobQueue` workers 61,350,700 (21.76 %),
the four `db prefetch` threads 20,347,243 (7.22 %), the two NuDB writer
threads 7,729,472 (2.74 %).

**A rotation fell inside the run.** Between sample 6 and sample 7 (ledgers
9,312,033 to 9,312,053) thread 1131314 disappeared and thread 1139342 appeared,
both named `SHAMapStore`. In that minute the process `rchar` was 199,406,276,
against 3.8 to 12.9 million in every other minute, and `write_bytes` was
6,955,008 against 1.3 to 2.6 million. The three young `SHAMapStore` threads
started 156,393 and 154,682 clock ticks apart (100 ticks a second), so about
26 minutes between rotations.

**The exited thread.** Thread 1131314 did no I/O during the run (its counters
were the same in all six samples it was seen in: it belonged to the archive
database). When it exited, the exited total of the process grew by exactly
its lifetime counters: `write_bytes` 35,250,176, `wchar` 29,447,089,
`rchar` 13,608,456 (`exited_growth_lo` = `exited_growth_hi`).

**Reconciliation.** For all seven counters the sum of the per-thread deltas
equals the process delta, with a difference of 0 and a read skew of 0.

**Since the process started (25.27 days before the last sample).**

| Figure | write_bytes | Share |
| --- | --- | --- |
| Process total | 85,072,752,640 (85.07 GB, about 3.37 GB a day) | 100 % |
| The 23 threads alive at the last sample | 32,049,082,368 (32.05 GB) | 37.67 % |
| of which the four `JobQueue` workers | 29,233,868,800 | 34.36 % |
| of which the long-lived `SHAMapStore` thread | 2,641,580,032 | 3.11 % |
| Threads that have exited | 53,023,670,272 (53.02 GB) | 62.33 % |

An operator who adds up the `task/*/io` files of this node gets 32.05 GB and
misses 62.33 % of what the process wrote. The exited share since start
(62.33 %) is close to the two NuDB writer threads' share in this run
(63.31 %), and one retired writer thread carries about 35 MB, so the exited
total is mostly retired NuDB writer threads (NOTE.md section 4). That last
step is an inference from this one run and the source, not a measurement of
every exited thread.

Other since-start figures: `read_bytes` 588,398,592 against `rchar`
495,024,410,434 (0.12 %); the long-lived `SHAMapStore` thread has 53.24 % of
all `rchar`; `cancelled_write_bytes` 0.
