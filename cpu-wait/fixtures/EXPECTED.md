# Hand working for the fixtures

Worked out on paper before the checks in `selftest.py` were written. One tick
is 1/100 s (`clk_tck=100`), so 1 tick = 10,000,000 ns.

## base.txt

Three samples at 1000 s, 1060 s and 1120 s: window 120 s, 2 intervals of 60 s.
Ledgers 100 to 150: 50. The thread floor is 0.1 % of 120 s = 0.12 s.

Per thread, last value minus first value (a thread that appears after the
first sample counts from zero; one that leaves counts up to its last sample):

| tid | name | life | run ns | wait ns | slices | vol | invol | share = wait / (run + wait) | wait per slice | grade |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 10 | main | all 3 samples | 30,000,000 | 1,000,000 | 20 | 18 | 3 | 1/31 = 3.23 % | 50.0 us | OK (wait 0.001 s is under the floor) |
| 11 | io svc #0 | all 3 | 7,030,000,000 | 2,000,000,000 | 10,000 | 6,000 | 4,000 | 2/9.03 = 22.15 % | 200.0 us | WATCH |
| 12 | JobQueue | all 3 | 1,400,000,000 | 150,000,000 | 2,000 | 1,800 | 200 | 0.15/1.55 = 9.68 % | 75.0 us | OK (over the floor, share under 20 %) |
| 13 | JobQueue | samples 1-2 (exited) | 300,000,000 | 300,000,000 | 600 | 400 | 200 | 50.00 % | 500.0 us | WATCH |
| 14 | JobQueue | samples 2-3 (born) | 400,000,000 | 130,000,000 | 500 | 440 | 60 | 0.13/0.53 = 24.53 % | 260.0 us | WATCH (0.13 s is over the floor) |
| 15 | SHAMapStore | sample 2 only | 40,000,000 | 5,000,000 | 20 | 15 | 5 | 5/45 = 11.11 % | 250.0 us | OK (under the floor) |

Totals: run 9.200 s, wait 2.586 s, share 2.586/11.786 = 21.94 % (WATCH, limit
10); 2.586/120 = 2.155 % of the window; slices 13,140, 2,586,000 us / 13,140 =
196.8 us (OK, limit 1000); vol 8,673, invol 4,468, 4,468/13,141 = 34.00 % (OK,
limit 50); per ledger 173.5 and 89.4. Three threads WATCH.

Share of all waiting: 77.34, 11.60, 5.80, 5.03, 0.19, 0.04 % (order of the
thread lines). By name: io svc #0 2.000 s; JobQueue 0.580 s of 2.680 s busy =
21.64 %, 22.43 % of all waiting, 580,000 us / 3,100 slices = 187.1 us.

Intervals: 1 = 0.0004 + 1 + 0.1 + 0.3 + 0.01 + 0.005 = 1.4154 s waiting, run
5.120 s, 21.66 %; 2 = 0.0006 + 1 + 0.05 + 0.12 = 1.1706 s, run 4.080 s,
22.29 %. Their sum is the total, 2.586 s. Cgroup pressure 1.0 s and 1.4 s:
1.67 % and 2.33 %.

Ticks: threads 655 user + 262 system = 917; process 6660 + 1765 - 6000 - 1500
= 925; not attributed 8; tolerance 2 x 6 threads + 2 ticks of read skew = 14.
Run time 9.200 s = 920 ticks against 917: difference 3.0, tolerance 12.

Cgroup: usage 9.600 s, process 9.250 s, other 0.350 s = 3.65 % (OK, limit 5);
tolerance (4 + 2) ticks = 0.060 s. Periods 1,200, throttled 3, 0.240 s
(WATCH). Pressure: cgroup some 2.4 s = 2.00 % (OK), full 0.6 s = 0.50 %; host
some 12 s = 10.00 % (WATCH). Host ticks: 900 + 0 + 300 + 22,100 + 60 + 0 + 40 +
600 = 24,000; steal 600 = 2.50 % (WATCH, limit 2); busy (24,000 - 22,100 -
60) / 24,000 = 7.67 %; iowait 0.25 %. Load 0.50, 0.75, highest 1.25.

Overall WATCH, exit 1.

## mini.txt

Two samples 100 s apart, 25 ledgers; the floor is 0.1 s. Thread 1: run 0.550
s, wait 0.020 s (3.51 %), 111 slices (180.2 us), vol 100, invol 10. Thread 2:
run 0.400 s, wait 0.030 s (6.98 %), 89 slices (337.1 us), vol 60, invol 30.
Totals: run 0.950 s, wait 0.050 s = 5.00 %, 200 slices = 250.0 us, invol
40/200 = 20.00 %. Process 95 ticks = threads 95 ticks. Cgroup 0.960 s, other
0.010 s = 1.04 %; 1,000 periods, none throttled. Pressure 1.00 % and 2.00 %.
Host ticks 600 + 300 + 39,000 + 20 + 40 + 40 = 40,000; steal 0.10 %; busy
(40,000 - 39,000 - 20) / 40,000 = 2.45 %. Every check OK, exit 0.
