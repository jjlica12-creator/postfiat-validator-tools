# The fixtures, worked by hand

The figures below were worked out by hand before the tool was first run on
`base.txt`; `selftest.py` part 1 holds them as a table (127 values) and they all
matched on the first run. `base.expected.txt`, `mini.expected.txt` and
`awk.expected.txt` are the tool's and the recount's complete output, saved after
that comparison; the self-test compares against them so that any later change
of a line shows.

## base.txt (hz=100, so one tick is 10 ms; four counter lines, three intervals of 60 s)

Processes:

| id | what | first seen | end | CPU ticks | faults | lifetime bounds |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `cron`, child of the node, there before the window | 1000.0 s | alive | (14+42) - (13+40) = 3 | (170+1) - (160+1) = 10 | none (it did not start in the window) |
| 2 | `curl` from outside | 1010.0 s, age 501000 - 500997 = 3 ticks = 30 ms | missed at 1010.1 s, last read 1010.0 s | 2+1 = 3 | 1200+2 = 1202 | 30 + 0 = 30.0 and 30 + 100 = 130.0 ms |
| 3 | first `runc:[2:INIT]`, then `curl` | 1030.0 s, age 1 tick = 10 ms | missed at 1030.3 s, last read 1030.2 s | 3+2 = 5 | 1300 | 10 + 200 = 210.0 and 10 + 300 = 310.0 ms |
| 4 | `sh`, child of `cron` | 1070.0 s, age 5 ticks = 50 ms | missed at 1070.5 s, last read 1070.4 s | 1+1 = 2 | 300 | 50 + 400 = 450.0 and 50 + 500 = 550.0 ms |
| 5 | `sleep` from outside | 1100.0 s | alive | 0+1 = 1 | 150 | none (it did not end) |

- Counts: 5 seen, 1 there before, 4 started, 3 ended, 2 alive at the end, 1 PID glimpsed (`g` line).
- Names: `curl` 2 (ids 2 and 3, by last name), 2 starts in 3 minutes = 0.667 a minute, polls 1 to 3, lifetimes: lowest lower bound 30.0, upper bounds 130.0 and 310.0, lower middle 130.0, largest 310.0; CPU 3+5 = 8 ticks, faults 1202+1300 = 2502. `sh` and `sleep` 1 start each = 0.333 a minute.
- Interval 1 (1000 to 1060 s): starts 2 (ids 2, 3). cgroup CPU (8,300,000 - 5,000,000)/1000 = 3300.000 ms; node (1250+570) - (1000+500) = 320 ticks = 3200.000 ms; started 8 ticks = 80.000 ms; remainder 20.000 ms. Faults: cgroup 2700; node (2150+21) - (2000+20) = 151; started 2502; remainder 47.
- Interval 2 (1060 to 1120 s): starts 2 (ids 4, 5). CPU 3250.000 - 3200.000 - 30.000 = 20.000 ms. Faults 500 - 30 - (300+150) = 20.
- Interval 3 (1120 to 1180 s): no start. CPU 3210.000 - 3200.000 = 10.000 ms. Faults 40 - 35 = 5.
- Whole window: CPU cgroup 9760.000, node (1755+705) - 1500 = 960 ticks = 9600.000, others 3+3+5+2+1 = 14 ticks = 140.000, remainder 20.000 = 0.20 %. Faults cgroup 3240, node 2236 - 2020 = 216, others 10+1202+1300+300+150 = 2962, remainder 62 = 1.91 %. Major faults cgroup 53 - 50 = 3, node 1, others 2 (id 2), remainder 0.
- The three interval fault remainders add to 72, the window's is 62: the difference is the 10 faults of `cron`, which is in the window figure but in no interval (it did not start in one).
- Shim: CPU (906+404) - (900+400) = 10 ticks = 100.000 ms; faults (72700+9) - (70000+7) = 2702. Ended outside-started processes seen: ids 2 and 3, 80.000 ms and 2502 faults = 92.60 % of 2702.
- Reaped by processes seen: `cron` (121+29) - (120+28) = 2 ticks = 20.000 ms, (1000+2) - (700+2) = 300 faults. By the node: nothing.
- Bound: one ended process seen in one poll only (id 2); smallest started process 150 faults (id 5); one interval without a start, its remainder 5 faults and 10.000 ms; two intervals with starts, remainder per start 47/2 = 23.5 and 20/2 = 10.0.
- Host: forks 9200 - 9000 = 200; pids 24 to 25; peak 40 and 40; node threads 23 to 24.
- All eight checks OK; verdict OK.

## mini.txt (two counter lines; no shim lines, the second node line missing, no polls line, no `@container after`, no `@end`, `pids.peak` unreadable)

`container_unchanged`, `polling`, `cpu_recon`, `fault_recon`, `missed_bound`, `shim_cover` and `pids_peak` are UNKNOWN (seven); `resolved` is OK because the one process seen has its end line. Verdict UNKNOWN, exit code 2. mini.txt is its own small file, not base.txt with lines removed; the one-at-a-time removals from base.txt are the `case` lines of the self-test.
