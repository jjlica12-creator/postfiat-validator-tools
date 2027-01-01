## 9. Limits and deviations

- **The live runs cannot be replayed by a reader.** They rest on the raw lines published here and on the hashes the host printed; everything after the raw lines (tool, recount, arithmetic) can be rerun from this folder.
- **The main run did what the task asked (about 15 minutes of sub-second polling) and missed most of what ran.** That is reported as the result, not repaired: the 0.1 s figures stand as collected, and the second run at 0.01 s was added to put names and lifetimes on what the counters showed. The second run is 7 minutes, not 15, and saw 4 commands; its figures per command come from those 4.
- "About 12 commands" in the main run is an inference from counters (bursts per interval, and the shim's total divided by the second run's per-command figure, 11.6), not a count of processes seen.
- What the commands are is inferred from the parent (`runc`), the name (`curl`) and the number of arguments. Arguments were not recorded on purpose.
- A command's counters are last read up to one poll before it ends, so its last few milliseconds are not in them; and they include what it did before it joined the cgroup. The remainder mixes the two, with opposite signs.
- Process CPU time is in 10 ms ticks; a command of about 30 ms is 3 or 4 ticks, so per-command CPU figures are coarse. The cgroup's figure is in microseconds.
- The counter lines (cgroup, node, shim) are read one after another, some tens of microseconds apart, not at one instant.
- Only the container's own cgroup was read. The runtime's helper processes outside it are visible only as the difference between the shim's `c` fields and the commands seen.
- `cron`'s past children (finding 16) were not identified.
- The 5 % limits and the `missed_bound` rule are working values, not kernel facts.
- One window on one node, on a quiet afternoon; another host's monitoring will differ.
- Work done by Claude Code (an AI assistant) under the operator's direction.
