# Hand working for fixtures/base.txt

Three samples at 1000.000, 1060.500 and 1121.250 s (elapsed 121.250 s),
ledgers 500, 520, 540 (40 ledgers). Sizes per sample, blocks in brackets.

| File (device:inode) | Sample 1 | Sample 2 | Sample 3 | grown | shrunk | net | alloc_grown | alloc_net | life |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| debug.log (8:101), append, pos 1000/3000/6000 | 1000 [8] | 3100 [8] | 6000 [16] | 2100+2900 = 5000 | 0 | 5000 | 8 x 512 = 4096 | 4096 | persistent |
| ledger.db (8:102) | 8192 [16] | 8192 [16] | 12288 [24] | 4096 | 0 | 4096 | 4096 | 4096 | persistent |
| ledger.db-wal (8:103) | 4000 [8] | 12000 [24] | 4000 [8] | 8000 | 8000 | 0 | 16 x 512 = 8192 | 0 | persistent |
| ledger.db-shm (8:104) | 32768 [64] | same | same | 0 | 0 | 0 | 0 | 0 | persistent |
| nudb/a/nudb.dat (8:105), append, pos 0 | 10000 [24] | 15000 [32] | 21000 [48] | 5000+6000 = 11000 | 0 | 11000 | (8+16) x 512 = 12288 | 12288 | persistent |
| nudb/a/nudb.key (8:106) | 8192 [16] | same | same | 0 | 0 | 0 | 0 | 0 | persistent |
| nudb/a/nudb.log (8:107), append | 0 [0] | 2048 [8] | 0 [0] | 2048 | 2048 | 0 | 4096 | 0 | persistent |
| wallet.db (8:108), two descriptors | 4096 [8] | same | same | 0 | 0 | 0 | 0 | 0 | persistent |
| old file.tmp (8:109), deleted | 500 [8] | 300 [8] | absent | 0 | 200 | -200 | 0 | 0 | closed |
| audit.log (8:110), append, pos 700/900 | 700 [8] | 900 [8] | absent | 200 | 0 | 200 | 0 | 0 | closed |
| nudb/b/nudb.dat (8:120), append | absent | 92 [8] | 5092 [16] | 5000 | 0 | 5000 | 4096 | 4096 | opened |
| audit.log (8:131), append | absent | absent | 50 [8] | 0 | 0 | 0 | 0 | 0 | opened |
| scratch.bin (9:5) | absent | 100 [8] | absent | 0 | 0 | 0 | 0 | 0 | transient |
| /dev/null (5:5) | 0 | 0 | 0 | left out of every total | | | | | |

`/tmp/scratch.bin` has the same inode number as `/dev/null` on another device:
they must stay two files. `audit.log` has two inodes: one replaced path.

Totals over the 13 files that are not devices:

- grown = 5000 + 4096 + 8000 + 11000 + 2048 + 200 + 5000 = 35344
- shrunk = 8000 + 2048 + 200 = 10248; net = 35344 - 10248 = 25096
- alloc_grown = 4096 + 4096 + 8192 + 12288 + 4096 + 4096 = 36864;
  alloc_net = 36864 - 8192 (WAL) - 4096 (nudb.log) = 24576
- per ledger = 35344 / 40 = 883.6

By kind (files, grown): log 3, 5200; sqlite-db 2, 4096; sqlite-wal 1, 8000;
sqlite-shm 1, 0; nudb-data 2, 16000; nudb-key 1, 0; nudb-log 1, 2048;
other 2, 0. Shares of 35344: 14.71, 11.59, 22.63, 0, 45.27, 0, 5.79, 0.
Life: 8 persistent, 2 opened, 2 closed, 1 transient.

Process counters (first p, first q, last p, last q):

- write_bytes 40960, 45056, 122880, 126976: change 81920; lower bound
  122880 - 45056 = 77824; upper bound 126976 - 40960 = 86016
- wchar 50000, 50100, 140000, 140200: 90000, 89900, 90200
- syscw 100, 101, 520, 521: 420, 419, 421

Reconciliation: visible = 35344 / 81920 = 43.14 %; not visible 46576
(56.86 %); against the upper bound 35344 / 86016 = 41.09 %, against the lower
35344 / 77824 = 45.42 %; alloc_grown 36864 / 81920 = 45.00 %; write_bytes of
wchar 81920 / 90000 = 91.02 %; write_bytes per ledger 81920 / 40 = 2048.0.

Descriptors: first sample 12 file descriptors + 3 sockets + 1 pipe + 2
anonymous inodes = 18; last sample 12 + 4 + 1 + 2 = 19. One `gone` line.

Checks: complete OK, restart OK, counters OK, descriptors WATCH (1 gone line),
stable_set WATCH (2 opened, 2 closed, 1 transient, 1 replaced path), append OK
(6 append-flag files, no position past the size), coverage OK (35344 is below
86016), ledgers OK (40). Overall WATCH, exit code 1.

The MINI input inside `selftest.py`: two samples 10.000 s apart, 4 ledgers, a
log that grows from 500 to 1500 (position the same) and a key file that stays
at 4096; write_bytes 8192 to 20480 = 12288, so visible = 1000 / 12288 = 8.14 %,
not visible 11288 (91.86 %); wchar 2000 to 9000 = 7000, write_bytes of wchar
175.54 %; per ledger 250.0 and 3072.0. All eight checks OK, exit code 0.
