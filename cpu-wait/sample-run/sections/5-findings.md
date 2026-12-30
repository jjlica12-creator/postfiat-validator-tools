## 5. Findings

**Verdict: OK. In these 15 minutes the node was not waiting for a CPU in any
way the tool can see.** All fourteen checks are OK; no counter was missing, so
nothing is UNKNOWN.

- **Run-queue delay is small and even.** All threads together ran for 48.568 s
  and waited 2.518 s: 4.93 % of the time they wanted a CPU (limit 10), 0.280 %
  of the window. The mean wait before a turn on a CPU was 7.2 microseconds
  over 347,950 turns (limit 1000). Per minute the share stayed between 4.20 %
  and 6.54 % (the `interval` lines); there was no burst.
- **Who waits.** The four `JobQueue` workers hold 57.78 % of all waiting
  (1.455 s; 14.28 % to 15.01 % each, about 26 microseconds per turn). The
  network thread `io svc #0` does 81.6 % of the running (39.650 s of 48.568 s)
  and holds 37.74 % of the waiting (0.950 s), but waits only 2.34 % of its
  time, 3.4 microseconds per turn. Everything else is 4.5 % of the waiting.
  No thread reaches both thread limits (20 % share and 0.9 s, which is 0.1 %
  of this window).
- **Why the floor is there.** One `SHAMapStore` thread (tid 1487) has a wait
  share of 90.77 %, and the four `db prefetch` threads 40 % to 44 %, but they
  waited 0.035 s and 0.008 s each in 15 minutes. They run so little that their
  short waits are a large share of their time.
- **Switches.** 334,661 voluntary and 13,289 involuntary: 3.82 % involuntary
  (limit 50). Per ledger: 1,119.3 and 44.4. The `JobQueue` workers are the
  ones that get taken off a CPU (17.70 % to 19.09 % of their switches);
  `io svc #0` almost never is (1.06 %).
- **Throttling: none, and none possible.** The container has no CPU quota
  (`cpu.max` reads `max 100000`), so `nr_periods`, `nr_throttled` and
  `throttled_usec` are 0 in the first and the last sample. The grade is OK
  because both files were read, not because a counter was missing.
- **Pressure.** The container's CPU pressure `some` rose by 2.931 s (0.33 % of
  the window, limit 5) and `full` by 2.348 s (0.26 %). The host's rose by
  5.199 s (0.58 %), more than the container's, so part of the host's
  pressure came from outside the container.
- **Stolen time.** 251 of 178,171 host ticks: 0.14 % (limit 2). The host was
  3.57 % busy; the 1-minute load was at most 0.38.
- **What else is in the cgroup.** Two processes in every sample, 24 threads:
  the node (23 threads) and one more. The look after the run showed it is a
  `cron` process with 4 seconds of CPU time in 26 days. The cgroup used
  0.352 s more CPU than the node's process (0.72 %, limit 5), so the cgroup
  figures are the node's for practical purposes.

Two things this run does not explain, stated as open:

1. The container's pressure `some` time (2.931 s) is larger than the waiting
   time summed over the node's threads (2.518 s). The note says the two need
   not be equal; it does not say which should be larger. Things that are in
   the pressure figure and not in the thread sum: the `cron` process, any
   process started in the container during the window, and node threads that
   lived shorter than a minute. Which of these it is was not measured.
2. The process used 17 ticks (0.17 s) more than its 23 threads together, with
   no thread seen to start or end. This is inside the tolerance (47 ticks).
   Threads that start and end between two samples would do this; none was
   seen, so this is a reading, not a finding.

For the operator: nothing to change. On two cores with one busy network
thread and four job workers, the node waits about 5 % of the time it wants a
CPU, a few microseconds at a time, and is neither throttled nor short of
host CPU.

## 6. Reconciliation arithmetic (from the first and last sample of collect.txt)

```
window        1798592003707749810 - 1798591102908532215 ns          = 900.799 s
ledgers       9341038 - 9340739                                     = 299
process       (9295158 + 2433783) - (9291303 + 2432765) ticks       = 4873 = 48.73 s
threads       sum of user and system ticks of the 23 threads        = 4856
not attributed  4873 - 4856                                         = 17 ticks
tolerance     2 x 23 threads + 1 tick of read skew (q - p, sample 1) = 47 ticks   -> OK
run time      48.568 s x 100 = 4856.8 ticks against 4856            = +0.8, tolerance 46 -> OK
cgroup        118379896968 - 118330814819 usec                      = 49.082 s
other         49.082 - 48.730                                       = 0.352 s = 0.72 % of the cgroup
pressure      cgroup some 7177666910 - 7174736296 usec              = 2.931 s = 0.33 %
              cgroup full 5602484048 - 5600135927 usec              = 2.348 s = 0.26 %
              host some   12432642227 - 12427443044 usec            = 5.199 s = 0.58 %
host ticks    4113 user + 0 nice + 1229 system + 171466 idle + 342 iowait + 0 irq + 770 softirq + 251 steal = 178171
steal         251 / 178171                                          = 0.14 %
busy          (178171 - 171466 - 342) / 178171                      = 3.57 %
throttling    nr_periods 0 - 0, nr_throttled 0 - 0, throttled_usec 0 - 0
```
