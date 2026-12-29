# Expected values for `base.txt`, worked out by hand

`base.txt` is made up. Counter order on every line:
rchar, wchar, syscr, syscw, read_bytes, write_bytes, cancelled_write_bytes.

## How the file was built

Threads that exited before the run left this much in the process total (R0):
`5000 9000 50 90 4096 81920 0`.

| Sample | Thread 11 JobQueue | Thread 12 db prefetch #1 | Thread 13 SHAMapStore | Thread 14 SHAMapStore |
|---|---|---|---|---|
| 1 | 1000 4000 10 40 0 40960 0 | 8000 0 80 0 8192 0 0 | 300 6000 3 60 0 61440 4096 | not started |
| 2 | 1600 7000 16 70 0 73728 0 | 9000 0 90 0 8192 0 0 | 300 6500 3 65 0 65536 4096 | 50 800 1 8 4096 8192 0 |
| 3 | 2500 9000 25 90 0 98304 0 | 9500 0 95 0 12288 0 0 | exited | 70 2800 2 28 4096 28672 0 |

Thread 13 went on after sample 2 and exited with `300 7000 3 70 0 69632 4096`.
From then on the exited total is R0 + that = `5300 16000 53 160 4096 151552 4096`.

Process line = exited total + the threads in that sample:

- p1 = R0 + (9300 10000 93 100 8192 102400 4096) = `14300 19000 143 190 12288 184320 4096`
- q1 = p1 + (0 100 0 1 0 4096 0), as if thread 11 wrote while the threads were being read
- p2 = q2 = R0 + (10950 14300 110 143 12288 147456 4096) = `15950 23300 160 233 16384 229376 4096`
- p3 = (5300 16000 53 160 4096 151552 4096) + (12070 11800 122 118 16384 126976 0) = `17370 27800 175 278 20480 278528 4096`
- q3 = p3 + (10 0 1 0 0 0 0)

Times: 1000.0 s, 1060.0 s, 1120.5 s. Ledgers: 1000, 1015, 1030. One `gone 15` line in sample 3.

## Expected figures

- Window: 3 samples, 120.500 s, 30 ledgers, at most 4 threads.
- Process (p3 - p1): `3070 8800 32 88 8192 94208 0`.
- Per ledger: write_bytes 94208/30 = 3140.3; wchar 293.3; rchar 102.3; read_bytes 273.1; syscw 2.9.
  storage_read_pct = 8192/3070 = 266.84 (above 100 only because the numbers are made up).
- Threads:
  - 11, persistent, 3 samples: `1500 5000 15 50 0 57344 0`; write share 57344/94208 = 60.87 %; wchar 56.82 %; rchar 48.86 %; 1911.5 write bytes per ledger.
  - 14, born (counted from zero), 2 samples: `70 2800 2 28 4096 28672 0`; 30.43 %; 31.82 %; 2.28 %; 955.7.
  - 13, exited, 2 samples, last seen minus first: `0 500 0 5 0 4096 0`; 4.35 %; 5.68 %; 0.00 %; 136.5.
  - 12, persistent, 3 samples: `1500 0 15 0 4096 0 0`; 0.00 %; 0.00 %; 48.86 %; 0.0.
- Sum of the threads: `3070 8300 32 83 8192 90112 0`.
- By name: JobQueue (1 thread); SHAMapStore (2 threads) `70 3300 2 33 4096 32768 0`, 34.78 % / 37.50 % / 2.28 %; db prefetch #1.
- Intervals: sample 2: 60.000 s, 15 ledgers, rchar 1650, wchar 4300, read_bytes 4096, write_bytes 45056.
  Sample 3: 60.500 s, 15 ledgers, 1420, 4500, 4096, 49152.
- Lifecycle: 2 persistent, 1 born, 1 exited, 0 transient, 1 gone line, 2 ended (exited + transient + gone), 0 renamed.
- Reconciliation (process, threads, difference, allowed read skew = (q1 - p1) + (q3 - p3), grade):
  - rchar 3070, 3070, 0, 10, OK
  - wchar 8800, 8300, 500, 100, WATCH (what thread 13 wrote after it was last seen)
  - syscr 32, 32, 0, 1, OK
  - syscw 88, 83, 5, 1, WATCH
  - read_bytes 8192, 8192, 0, 0, OK
  - write_bytes 94208, 90112, 4096, 4096, OK (exactly at the limit)
  - cancelled_write_bytes 0, 0, 0, 0, OK
- Since start (sample 3): process `17370 27800 175 278 20480 278528 4096`; live threads `12070 11800 122 118 16384 126976 0`.
  - Thread shares of the process total (write, wchar, rchar): 11: 35.29, 32.37, 14.39; 14: 10.29, 10.07, 0.40; 12: 0.00, 0.00, 54.69.
  - Exited threads, low (p3 - live): `5300 16000 53 160 4096 151552 4096`; high (q3 - live): `5310 16000 54 160 4096 151552 4096`.
  - Shares: write 151552/278528 = 54.41 %; wchar 16000/27800 = 57.55 %; rchar 5300/17370 = 30.51 % and 5310/17380 = 30.55 %; read_bytes 4096/20480 = 20.00 %.
- Growth of the exited total in the window: low = (p3 - live3) - (q1 - live1) = `300 6900 3 69 0 65536 4096`;
  high = (q3 - live3) - (p1 - live1) = `310 7000 4 70 0 69632 4096`. The true value, the whole life of thread 13
  (`300 7000 3 70 0 69632 4096`), lies between them.
- Checks: complete yes/OK; same_process yes/OK; counters_forward 0/OK; reconcile WATCH; exited_remainder 54/OK
  (the smallest of the seven high values, syscr). Overall WATCH, exit code 1. 39 output lines.

## MINI (inside selftest.py)

Two threads, two samples 10 s and 4 ledgers apart, no exits. Process `30 60 3 6 0 8192 0`;
thread 1 `20 40 2 4 0 4096 0`; thread 2 `10 20 1 2 0 4096 0`. Everything reconciles with a
skew of 0, the exited total is 0 for all seven counters, overall OK, exit code 0.
The edge cases in selftest.py change one or two values of MINI or base.txt; the expected
result is written next to each case.
