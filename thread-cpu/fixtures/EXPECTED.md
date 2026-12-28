# Hand working for `base.txt`

Three samples at 1000.000, 1060.500 and 1120.250 s (window 120.250 s, intervals
60.500 and 59.750 s), 100 ticks a second, 2 CPUs, ledgers 500 to 540.

| Thread (id/start) | Case | user | system | CPU ticks | run ns | wait ns | turns | vol | invol |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 10/5 `alpha` | in all three | 220-100 = 120 | 95-50 = 45 | 165 | 1,652,000,000 | 300,000,000 | 30 | 22 | 8 |
| 11/5 `io svc #0` (shows `doJob: x` in sample 2) | in all three, renamed | 600 | 100 | 700 | 7,004,000,000 | 1,250,000,000 | 800 | 630 | 170 |
| 12/6 `io svc #0` | in all three, same name as 11 | 7 | 3 | 10 | 101,000,000 | 4,000,000 | 14 | 12 | 2 |
| 13/6 `gamma` | gone by sample 3 (exited) | 20 | 5 | 25 | 251,000,000 | 15,000,000 | 20 | 13 | 7 |
| 14/7 `old` | sample 1 only (exited) | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| 20/9000 `beta` | new in sample 2 (born): whole last count | 9 | 2 | 11 | 112,000,000 | 20,000,000 | 11 | 8 | 3 |
| 21/9100 `delta` | sample 2 only (transient) | 3 | 2 | 5 | 52,000,000 | 1,000,000 | 4 | 3 | 1 |
| 14/9500 `new` | id 14 reused, new in sample 3 (born) | 2 | 1 | 3 | 31,000,000 | 2,000,000 | 3 | 2 | 1 |
| Sum | | 761 | 158 | 919 | 9,203,000,000 | 1,592,000,000 | 882 | 690 | 192 |

- Process: user 2746-2000 = 746, system 1190-1000 = 190, together 936 ticks = 9.36 s;
  9.36 / 120.25 = 7.78 % of one core, 3.89 % of two; 9360 ms / 40 ledgers = 234.0.
- Unattributed: 936 - 919 = 17. Tolerance: 2 x 6 (sample 2 has six threads) + 1
  (first sample: 2001+1000 against 2000+1000) + 3 (last: 2748+1191 against
  2746+1190) = 16. 17 is above it and four threads ended (13/6, 14/7, 21/9100 and
  one `gone` line), so WATCH.
- Running time against ticks: 9.203 s x 100 - 919 = 1.3 ticks, tolerance 12: OK.
- Shares: 700/919 = 76.17 %, 165/919 = 17.95 %; `io svc #0` as a name 710/919 = 77.26 %.
- Peaks: thread 11 used 350 ticks in each interval, 3.5/59.75 = 5.86 %; thread 10
  used 80 then 85 ticks, 0.85/59.75 = 1.42 %; thread 13 used 25 in the first, 0.41 %.
- Waiting share of all threads: 1.592 / (9.203 + 1.592) = 14.75 %.
