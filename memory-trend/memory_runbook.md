# Memory-growth runbook

Run `memtrend.py collect DIR && memtrend.py analyze DIR` once a day (or after any memory alert).
The action is taken from **days to RAM plus swap exhaustion** (on a host without swap this equals
days to RAM exhaustion).

| Result | Exit | Meaning | What to do |
| --- | --- | --- | --- |
| `OK` (30 days or more) | 0 | Growth is real but far from the limit | Nothing now. Re-check weekly. Note the growth rate. |
| `PLAN` (14 to 30 days) | 1 | A restart will be needed this month | Check whether a newer validator release fixes the growth. Pick a quiet maintenance window. |
| `SCHEDULE` (7 to 14 days) | 1 | A restart is needed within two weeks | Fix a date and time for a planned restart. Check the last restart's time back to `proposing`, so the cost in missed validations is known. |
| `ACT` (under 7 days) | 2 | Memory runs out this week | Do the planned restart within 48 hours, at a time you choose. Do not wait for the kernel OOM killer: it stops the validator at a random time and can leave a slow recovery. |
| `NO_GROWTH` | 0 | Slope under 10 MiB/day | Nothing. |
| `INSUFFICIENT_DATA` | 3 | Under 24 h of history since the last reset | Run again a day after the restart. Do not reuse the old projection. |
| `TREND_UNCERTAIN` | 3 | Growth seen, but the fit is poor (R2 under 0.5) | Read `hourly.csv`. Look for a step or a daily cycle. Do not trust a date. |
| `UNKNOWN` | 3 | The snapshot has no MemTotal or SwapTotal | Fix collection (is `/proc/meminfo` readable?) and run again. |

Extra checks once the report says **RAM already full** or RAM exhaustion is under 7 days away:

1. Swap only helps while the swapped pages are cold. Read `/proc/pressure/memory`: if `some avg300`
   stays at 10% or more, the host is thrashing. Treat that as `ACT` whatever the date says.
2. `sar -W` shows pages swapped in per second. A steady non-zero `pswpin/s` means the validator
   is reading its own memory back from disk.
3. If the host has no swap, the RAM date is the real deadline. Adding swap is a host change and is
   the operator's decision; this tool never does it.

What the two dates mean: "consumed" is `MemTotal - MemAvailable + swap used`. "RAM exhausted" is the
time consumed reaches MemTotal, so from then on all growth goes to swap. "RAM plus swap exhausted"
is the time it reaches MemTotal + SwapTotal. Real trouble starts somewhat before either date,
because the kernel needs some free memory and page cache to work.

After a restart the tool starts a new segment (a fall of 300 MiB or more between two samples) and
fits only the newest one. Compare the new growth rate with the old one: the same rate means the
restart only bought time.
