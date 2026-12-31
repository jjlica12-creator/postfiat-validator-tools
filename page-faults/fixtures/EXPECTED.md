# Hand working for the fixtures

`base.expected.txt` and `mini.expected.txt` were typed from this working, not
copied from the tool. `selftest.py` part A compares the tool's output with
them word by word.

## base.txt (3 samples, 2 CPUs, tolerance 64 × 2 = 128)

Window: q timestamps 1000.5 s and 1120.5 s → 120.000 s. Ledgers 1040 − 1000 = 40.

Process (q lines): minor 5794 − 5010 = 784, major 322 − 301 = 21, faults 805.
Major share 21 × 100 / 805 = 2.6087 → 2.61. Per second 805 / 120 = 6.7083 → 6.708;
major per second 21 / 120 = 0.175; per ledger 805 / 40 = 20.125.

| Thread | Seen in samples | Life | Minor | Major | Faults | Share of 779 | Major share |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 10/77 postfiatd | 1 2 3 | full | 1004 − 1000 = 4 | 0 | 4 | 0.5135 → 0.51 | 0.00 |
| 11/80 JobQueue | 1 2 3 | full | 2500 − 2000 = 500 | 160 − 150 = 10 | 510 | 65.4685 → 65.47 | 1.9608 → 1.96 |
| 12/80 JobQueue | 1 2 3 | full | 1600 − 1500 = 100 | 46 − 40 = 6 | 106 | 13.6072 → 13.61 | 5.6604 → 5.66 |
| 13/81 io svc #0 | 1 2 3 | full | 340 − 300 = 40 | 7 − 5 = 2 | 42 | 5.3915 → 5.39 | 4.7619 → 4.76 |
| 14/90 SHAMapStore | 1 2 | vanished | 130 − 100 = 30 | 3 − 2 = 1 | 31 | 3.9795 → 3.98 | 3.2258 → 3.23 |
| 20/500 SHAMapStore | 2 | passing | 60 − 0 = 60 | 1 − 0 = 1 | 61 | 7.8306 → 7.83 | 1.6393 → 1.64 |
| 21/600 db prefetch #1 | 3 | appeared | 25 − 0 = 25 | 0 | 25 | 3.2092 → 3.21 | 0.00 |

Attributed: minor 4 + 500 + 100 + 40 + 30 + 60 + 25 = 759, major 0 + 10 + 6 + 2 + 1 + 1 + 0 = 20, faults 779.
Unattributed: 784 − 759 = 25 minor, 21 − 20 = 1 major, 26 in all; 26 × 100 / 805 = 3.2298 → 3.23 (under 5, OK).

Per name (faults, share of 779, major share, per ledger over 40):
JobQueue 510 + 106 = 616 (minor 600, major 16), 79.0757 → 79.08, 16/616 = 2.5974 → 2.60, 15.400;
SHAMapStore 31 + 61 = 92 (minor 90, major 2), 11.8100 → 11.81, 2/92 = 2.1739 → 2.17, 2.300;
io_svc_#0 42, 5.39, 4.76, 1.050; db_prefetch_#1 25, 3.21, 0.00, 0.625; postfiatd 4, 0.51, 0.00, 0.100.

Intervals (q lines): 2: minor 5400 − 5010 = 390, major 310 − 301 = 9, cgroup pgfault 90800 − 90000 = 800,
pgmajfault 712 − 700 = 12. 3: minor 5794 − 5400 = 394, major 322 − 310 = 12, cgroup 92000 − 90800 = 1200, 730 − 712 = 18.

Exited-thread part (R1), minor. Thread sums: sample 1 1000 + 2000 + 1500 + 300 + 100 = 4900;
sample 2 1000 + 2200 + 1560 + 330 + 130 + 60 = 5280; sample 3 1004 + 2500 + 1600 + 340 + 25 = 5469.
Low (p − sum): 5000 − 4900 = 100, 5400 − 5280 = 120, 5790 − 5469 = 321.
High (q − sum): 5010 − 4900 = 110, 120, 5794 − 5469 = 325.
Never falls: 100 ≤ 110, 120 ≤ 120, 321 ≤ 325. Largest growth 325 − 100 = 225.
Seen exits: thread 14 last seen 130, thread 20 last seen 60 → 190 ≤ 225, OK.
Major. Sums 100 + 150 + 40 + 5 + 2 = 297; 100 + 156 + 41 + 5 + 3 + 1 = 306; 100 + 160 + 46 + 7 + 0 = 313.
Low 300 − 297 = 3, 310 − 306 = 4, 322 − 313 = 9. High 301 − 297 = 4, 4, 9. Growth 9 − 3 = 6; seen exits 3 + 1 = 4 ≤ 6, OK.

Cgroup: pgfault 92000 − 90000 = 2000, pgmajfault 30, refault_anon 2, refault_file 15, pswpin 2, thp 1; processes 2 to 3.
Host: 25000, 80, 3, 400, 3, 1. Cgroup minus process 2000 − 805 = 1195. Cgroup share of host 2000 × 100 / 25000 = 8.00.
805 ≤ 2000 + 128, 2000 ≤ 25000 + 128, 30 ≤ 80 + 128: all OK. Major rate 0.175 < 10: OK.
pswpin moved by 2: WATCH; cause swap_seen. Verdict WATCH (11 checks, 10 OK, 1 WATCH); exit 1.

## mini.txt (2 samples, 1 CPU, tolerance 64)

Window 2030.25 − 2000.25 = 30.000 s, ledgers 508 − 500 = 8.
Process: minor 830 − 800 = 30, major 23 − 20 = 3, faults 33; major share 300 / 33 = 9.0909 → 9.09;
per second 1.100; major per second 0.100; per ledger 33 / 8 = 4.125.
Thread 5/50: 10 minor, 1 major, 11 faults, 33.33 %, major share 9.09. Thread 6/55: 20, 2, 22, 66.67 %, 9.09.
Per ledger: JobQueue 22 / 8 = 2.750; postfiatd 11 / 8 = 1.375. Unattributed 0.
Exited part, minor: sums 750 and 780; low and high 800 − 750 = 50 and 830 − 780 = 50. Major: 20 − 20 = 0, 23 − 23 = 0.
Cgroup: 33, 3, 0, 3, 0, 0. Host: 100, 5, 0, 10, 0, 0. Cgroup minus process 0; share of host 33.00.
All checks OK; pswpin and refault_anon did not move and there were major faults: cause file_only. Exit 0.

## Limits tested by editing these fixtures (selftest.py part B)

Coverage 5 of 100 → WATCH, 4 of 100 → OK, also with a negative remainder. Process 97 against cgroup 33 + 64 → OK,
98 → WATCH. Cgroup 164 against host 100 + 64 → OK, 165 → WATCH; major 69 against 5 + 64 → OK, 70 → WATCH.
Major faults 300 in 30 s = 10.000 a second → WATCH, 299 → OK; 3000 → ALERT, 2999 → WATCH.
Exited part growing by exactly the seen exits (190) → OK, by 180 → WATCH; a middle sample whose high bound (99)
is under an earlier low bound (100) → WATCH, equal (100) → OK.
