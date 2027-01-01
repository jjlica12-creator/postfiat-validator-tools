## 7. Findings

Main run (0.1 s polling, 900 s; figures from sections 3 to 6):

1. **Two processes other than the node were seen in 9,001 polls.** `cron`, a child of the node, was there before the window and throughout, and used no CPU tick and took no page fault in it. One process named `runc:[2:INIT]`, started from outside the cgroup (parent `runc`), was seen in a single poll, 20 ms old, with 484 faults and no CPU tick yet.
2. **The counters show that about 12 commands ran; polling at 0.1 s saw one of them, and that one only before it became the command.** In 10 of the 15 one-minute intervals the cgroup counted between 1,033 and 2,297 page faults more than the node and the seen process together; in the other 5 the cgroup's faults equal the node's exactly (remainder 0). The 10 intervals hold 12 bursts of roughly 1,000 to 1,200 faults (two of the intervals hold two). The shim collected 30,943 faults from children it waited for, which is 11.6 times the 2,664.5 per command of the second run.
3. **The fault reconciliation therefore does not close, and the tool says so**: cgroup 15,541 = node 1,911 + seen 484 + remainder 13,146 (84.59 %). `fault_recon` is WARN, and `missed_bound` is WARN because an interval without a seen start has a remainder (2,297) larger than the process seen (484). The remainder is the bound on what polling missed: at most 13,146 faults and 417 ms of CPU time in this window.
4. **CPU time closes to 0.86 %**: cgroup 48,607.051 ms = node 48,190.000 + seen 0 + remainder 417.051. The node is 99.14 % of the cgroup's CPU time. Spread over 12 commands the remainder is about 35 ms each.
5. **Of the cgroup's page faults in this window only 12.30 % were the node's** (1,911 of 15,541). Anyone who reads the container's `pgfault` as the node's fault rate is out by a factor of eight here.
6. **Major faults are all the node's**: cgroup 87, node 87, remainder 0.
7. `pids.peak` stayed at 40 and `pids.current` was 24 at every counter line (the node's 23 threads and `cron`): no more tasks existed at once than at some earlier time since the container started. Container StartedAt and RestartCount are the same before and after (lines 2 and 56 of section 3).

Second run (0.01 s polling, 420 s; section 8):

8. **At 0.01 s every command was seen: four, all the same shape.** Each is first seen as `runc:[2:INIT]` with 2 arguments, 0 or 1 tick old (under 20 ms) and already carrying 522 to 757 faults, becomes `curl` 29 to 40 ms later (three times with 11 arguments, once with 9), and is gone after 4 to 6 polls. Lifetimes are between 30.2 and 69.9 ms (lower bound of the shortest, upper bound of the longest), which is why a 100 ms poll sees about one in ten.
9. **These are the health checks that monitoring runs with `docker exec`**: the parent is the container runtime, outside the cgroup, and nothing else started in the window. The arguments were not recorded, so which check is which is not known from this data.
10. **Each costs the container about 1,200 to 1,400 page faults and about 30 ms of CPU time.** The three intervals with commands counted 1,429, 2,348 (two commands) and 1,222 cgroup faults; the four intervals without one counted 12 to 34, all of them the node's (remainder 0 in each). Per command the process itself shows 1,223 to 1,627 faults and 3 or 4 ticks.
11. **With every command seen the fault remainder turns negative**: cgroup 5,083 = node 151 + seen 5,777 + remainder -845 (-16.62 %), about -211 per command. A command's counters cover its whole life, the cgroup's only the part after it was moved in (NOTE.md section 4); the first sighting already has 522 to 757 faults. `fault_recon` is WARN for that reason, and `missed_bound` is OK: no interval without a start has any remainder.
12. **The shim collected 10,658 faults and 220 ms from children in this run, the four commands account for 5,777 and 130 ms (54.20 % of the faults).** The rest is the runtime's own helper processes, which never enter the cgroup.
13. CPU time closes to 0.13 %; 0.70 % of the cgroup's CPU time in this run was not the node's.
14. Two of 41,996 gaps between polls were longer than 20 ms (the largest 30 ms), so `polling` is WARN. Host load average around the run: 0.01 before, 0.02 after (`fast-host-load.txt`).

Both runs:

15. **This answers the open point of the page-fault report in this repository** (bursts of about 1,020 to 1,070 cgroup page faults in 7 of 15 intervals that were not the node's): they are these `docker exec` commands.
16. **`cron` has had children that did real work, but not in these windows**: its `c` fields stand at 12,559 + 2,838 ticks (153.97 s of CPU time) and 756,437 faults since the container started 28.9 days earlier, and did not move in either run. What those jobs are was not looked at.

For an operator: a container's cgroup counters include every health check run with `docker exec`; here that is most of the page faults and under 1 % of the CPU time. To list short commands, poll at 0.01 s for a few minutes; to know that they ran at all, the cgroup's counters against the node's, or the shim's `c` fields, are enough and cost nothing.
