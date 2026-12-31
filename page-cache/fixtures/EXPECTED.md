# Hand working of fixtures/base.txt

Written before the tool was first run on the fixture; `base.expected` holds the
resulting lines and matched the tool's output on the first run. Page size 4,096.

**Files** (cached pages in samples 1, 2, 3; size in pages = bytes / 4096 rounded up):

| id | role | source | cached | size in pages | note |
| --- | --- | --- | --- | --- | --- |
| d1/100 | sqlite_db | fd+dir | 10, 10, 10 | 10 | |
| d1/101 | sqlite_wal | fd+dir | 20, 28, 4 | 20, 30, 4 | lowest share 28/30 = 93.33 %; dirty + writeback 5, 8+2, 1 |
| d2/200 | store_dat | fd+dir | 950, 951, 940 | 1000, 1001, 1002 | 95.00, 95.00, 93.81 %; recent 0, 0, 3 |
| d2/201 | store_key | fd+dir | 100, 100, 90 | 100 | recent 0, 0, 2 |
| d3/300 | binary | map, lower2 | 300, 300, 300 | 2000 | 15.00 % |
| d4/400 | debug_log | fd+dir | 500, 501, 503 | 500, 501, 503 | last size 2,056,193 bytes = 502.0002 pages, so 503 |
| d4/401 | debug_log_old | dir | 300, 300, gone | 300 | not held |
| d5/100 | library | map, lower1 | 400, 400, 400 | 489 | same inode number as d1/100, other directory; 81.80 % |
| d4/402 | other | dir | none, 1, 2 | 2 | not held; appears in sample 2 |

**Sums**

| sample | held | listed | cgroup (file - shmem) | host (Cached + Buffers - Shmem) / 4 |
| --- | --- | --- | --- | --- |
| 1 | 10+20+950+100+300+500+400 = 2280 | 2280+300 = 2580 | 2710-10 = 2700 | 1,036,000/4 = 259,000 |
| 2 | 10+28+951+100+300+501+400 = 2290 | 2290+300+1 = 2591 | 2730-10 = 2720 | 1,036,400/4 = 259,100 |
| 3 | 10+4+940+90+300+503+400 = 2247 | 2247+2 = 2249 | 2312-12 = 2300 | 1,026,000/4 = 256,500 |

cover_lo = held/cgroup: 84.44, 84.19, 97.70. cover_hi = listed/cgroup: 95.56,
95.26, 97.78. node_of_host = cgroup/host: 1.04, 1.05, 0.90. listed_of_host: 1.00,
1.00, 0.88. Dirty + writeback pages of the cgroup: 7, 11+2 = 13, 2.

**Intervals**: 60.500 s and 59.750 s (elapsed 120.250 s); listed +11 and -342;
held +10 and -43; cgroup +20 and -420; host +100 and -2600; files that moved 4
(d1/101, d2/200, d4/400, d4/402 new) and 6 (d1/101, d2/200, d2/201, d4/400,
d4/401 gone, d4/402); ledgers 20 and 19.

**Checks**

- store_cached: (950+100)/1100 = 95.45, (951+100)/1101 = 95.46, (940+90)/1102 = 93.47 -> 93.47 in sample 3, OK.
- recent_evictions: 3 + 2 = 5 in sample 3 -> WARN.
- refault_rate: (1090 - 1000) / 120.25 s = 0.748 a second -> OK.
- dirty_backlog: 7/2710 = 0.26, 13/2730 = 0.48, 2/2312 = 0.09 -> 0.48 in sample 2, OK.
- reconcile: limits per sample are held <= 1.1 x cgroup (2970, 2992, 2530) and listed >= 0.9 x cgroup (2430, 2448, 2070); all inside -> OK; highest held share 97.70 in sample 3, lowest listed share 95.26 in sample 2.
- fincore_crosscheck: 8 files in sample 1 and 8 in sample 3 compared; two differ (d3/300 by 8 pages: allowed 8; d2/200 by 9 pages: allowed max(8, 940 x 1 % = 9) = 9) -> 0 outside, OK.
- verdict WARN (recent_evictions), no unknown part.

Every bound, extreme and limit that came out equal or untouched in the live run
is unequal or crossed here or in a variant in selftest.py part 2: held and
listed differ in every sample, the two reconcile extremes fall in different
samples, a file appears and one disappears, a WAL shrinks, two files share an
inode number, recent evictions and refaults are non-zero, and fincore is present.
