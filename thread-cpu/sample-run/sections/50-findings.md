## 5. Findings

Window: 900.700 s (15 intervals of 60.044 to 60.050 s), 297 validated ledgers
(19 or 20 a minute), 23 threads in every sample.

1. **One thread does four fifths of the work.** Thread 1465, `io svc #0`, used
   43.34 s of the 52.96 s attributed to threads: 81.84 %. That is 4.81 % of one
   core on average, between 269 and 326 ticks in each minute, peak minute
   5.43 %. This node has a single I/O service thread (NOTE.md section 2: one
   thread on a two-core machine with the smallest node size, or when
   `[io_workers]` is 1; the config file was not read, so which of the two
   applies is not established).
2. **The four job queue workers share the rest evenly:** 2.28, 2.23, 2.23 and
   2.22 s, together 8.96 s (16.92 %). Their kernel name was `JobQueue` in all
   64 sightings; `doJob: ...` was never seen.
3. **Everything else is under 1 %:** four `SHAMapStore` threads 0.46 s; the
   four `postfiatd` threads 0.09 s; `LoadManager` 0.04 s; `grpc_global_tim`
   0.03 s; the four `db prefetch` threads 0.04 s together. Four threads did not
   run at all in 15 minutes (0 turns on a CPU): `default-executo`,
   `resolver-execut`, `postfiatd: grpc` and `LedgerCleaner`; so did the main
   thread (id 1178).
4. **Whole process:** 53.10 s of CPU (42.16 user, 10.94 system) = 5.90 % of
   one core, 2.95 % of the two CPUs, 178.8 ms of CPU per validated ledger.
5. **Waiting for a CPU is small:** 3.000 s against 52.938 s running, 5.36 %.
   The I/O thread waited 2.43 % of its time; the job workers 14.93 to 20.39 %
   (they wake in groups and there are two CPUs).
6. **Once-a-second threads match the note's reading.** `LoadManager` and
   `grpc_global_tim` each went to sleep 901 times in 900.7 s, and three of the
   four threads named `postfiatd` (ids 1466, 1471, 1472) exactly 900 times,
   with no involuntary switches. That fits the three once-a-second loops whose
   names are missing or refused (uptime clock, seconds clock, resource
   manager). Which id is which is not established.
7. **Names inherited from the creator, seen live.** A second thread called
   `io svc #0` (id 1479) ran 17 times and used under one tick; the source names
   only one such thread on this node. Besides the named `SHAMapStore` thread
   (id 1487, started with the process) there were two more with that name at
   any time: id 1067362 was last seen in sample 13 and id 1076000 first seen in
   sample 14, and the three start times are 1,556.13 s and 1,547.63 s apart.
   So something started from the SHAMapStore thread creates a helper about
   every 26 minutes and two are alive at a time. What creates them was not
   traced.
8. **Reconciliation holds.** Process 5,310 ticks, threads 5,296, unattributed
   14 (tolerance 46, one thread ended in the window). Running time from
   `schedstat` 52.938 s against 52.96 s of ticks: -2.2 ticks.
9. **Since the process started** (first sample, 25.0 days of uptime, not a
   window figure): thread 1465 holds 8,882,329 of the process's 11,086,839
   ticks (80.12 %), the four job workers 2,032,892 (18.34 %), and 102,646 ticks
   (0.93 %) belong to threads that no longer exist.

What this means for an operator: on a node set up like this one the validator's
CPU use is close to single-threaded, so the speed of one core is what matters,
and at about 5 % of a core there is a wide margin. In `top -H` the busy line
will be `io svc #0`; that is normal here, not a fault.
