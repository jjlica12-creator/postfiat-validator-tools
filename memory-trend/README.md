# memory-trend

`memtrend.py` answers one question for a validator host: **memory use keeps growing; how many days
are left?** It reads the history sysstat already keeps (`/var/log/sysstat/saDD` through `sadf -j`)
and one snapshot of `/proc`, fits a least-squares line to consumed memory, and projects when RAM,
and RAM plus swap, run out. Python 3 standard library only. It reads; it changes nothing on the host
and writes only into the output folder you name.

```
python3 memtrend.py collect /tmp/memtrend-run      # needs sysstat's sadf; no root needed
python3 memtrend.py analyze /tmp/memtrend-run      # can run on another machine
python3 memtrend.py selftest
bash crosscheck.sh /tmp/memtrend-run               # jq + awk recomputation, no Python
python3 mutants.py                                 # the self-test must catch 8 broken variants
```

How it works:

- consumed = `MemTotal - available + swap used`, per 10-minute sysstat sample. This stays
  continuous when swap is added or resized.
- A fall of 300 MiB or more between two samples is a restart: a new segment starts and only the
  newest segment is fitted.
- Samples are averaged per hour, then fitted. The report gives growth per day, its standard error,
  R2, and both dates with a range at slope plus or minus two standard errors.
- No projection is made when it would not be honest: `INSUFFICIENT_DATA` (under 12 hourly points or
  24 h in the newest segment), `NO_GROWTH` (under 10 MiB/day), `TREND_UNCERTAIN` (R2 under 0.5),
  `UNKNOWN` (no MemTotal or SwapTotal in the snapshot). A process that is not found shows as
  `UNKNOWN`, never as 0.
- Exit codes: 0 `OK`/`NO_GROWTH`, 1 `PLAN`/`SCHEDULE`, 2 `ACT`, 3 no projection.

Files: `memtrend.py`, `crosscheck.sh` (independent jq/awk check; exit 1 on any mismatch),
`mutants.py`, `run_live.sh` (the echoed live run), `memory_runbook.md` (what to do at each result),
`sample/` (one real run on a Post Fiat testnet validator host: inputs, outputs, transcript,
self-test and mutation output).

Sample result (a 4 GB host with 8 GB swap, validator process 12 days up):

```
memtrend 1.0.0  status=GROWING  action=OK
growth 170.4 MiB/day (174486 kB/day, std err 429) | R2 0.9987 | fitted level now 3352173 kB (3274 MiB)
RAM exhausted:          3.3 days -> 2026-12-18T22:50Z
RAM + swap exhausted:   51.4 days -> 2027-02-05T00:40Z
```

Limits: the line assumes growth stays linear; the dates are when consumed memory reaches the totals,
and pressure starts earlier; sysstat keeps 7 days by default, so the fit covers at most about a week;
the `--process` figures are a snapshot and are not part of the fit.
