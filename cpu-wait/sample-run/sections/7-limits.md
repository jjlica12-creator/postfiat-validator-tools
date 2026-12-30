## 7. Limits and deviations

- One node, one 15-minute window at a quiet time (host 3.57 % busy). It says
  nothing about a rotation of the node store, start-up or a busy network.
- The limits behind the grades are the tool's own working values (NOTE.md
  section 4), not kernel or postfiatd numbers.
- Samples are a minute apart; a thread that lived for less was not seen, and
  a burst inside a minute is averaged.
- Host ticks add up to 178,171, against 180,160 for 2 CPUs over 900.8 s
  (1.1 % fewer). The steal and busy shares use the 178,171. The difference
  was not looked into.
- The throttling check could only be exercised on made-up input: this
  container has no quota. The self-test covers a quota with throttled
  periods (fixtures/base.txt).
- The task asked to audit `../thread-cpu` first: it already collects each
  thread's `schedstat` and prints `wait_s` and `wait_pct`. This tool reuses
  its thread line format and its rule for threads that appear or leave, and
  adds the grading, the per-turn and per-interval figures, the cgroup, the
  pressure and the host readings. The CPU-share figures are not repeated.
- "Process" figures for waiting are sums over threads; the kernel has no
  process-wide run-queue delay in `/proc/PID/schedstat` (it is the first
  thread only).
- Besides the one collection there was a 2-sample probe before it and one
  `ps` look at the cgroup's processes after it (section 2).
- Done by Claude Code (an AI coding agent) under the operator's direction.
