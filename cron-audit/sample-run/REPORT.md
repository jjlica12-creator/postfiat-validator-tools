# Scheduled jobs inside a validator's container: one live read-only run

A live run of [`cronaudit.py`](../cronaudit.py) on one Post Fiat testnet validator (postfiatd
1.0.9 in Docker on Ubuntu). The work was done by Claude Code (an AI coding agent) under the
operator's direction: it wrote the tool and the tests, ran the read-only commands over ssh and
wrote this report. The operator's part was the direction and the access.

Everything on the host was read-only: no restart, no configuration change, no file written, no
command started inside the container, nothing installed. The validator is not identified here;
the snapshots hold schedule and rule files, file names, sizes and times, and nothing else.

What is and is not independently checkable: the tool, the fixtures, the tests and the analysis
of the published snapshots can be rerun by anyone. The snapshots themselves come from the
operator's host over the operator's ssh session; the hash the host printed shows each file is
unchanged since, not that the host was truthful. The run cannot be replayed by a reader.

## 1. Commands run on the validator host, and the hashes

Each snapshot is one ssh call. The tool is sent over standard input (`python3 -`), so no file
is written on the host; it reads through `/proc/PID/root` and starts nothing in the container.

```
ssh validator-host 'sudo python3 - collect --pid $(sudo docker inspect -f "{{.State.Pid}}" postfiatd) \
    --extra /etc/apt/apt.conf.d/docker-disable-periodic-update' < cronaudit.py > sample-run/snapshot-N.txt 2> sample-run/snapshot-N.host_sha256.err
```

| Snapshot | Taken (UTC) | Hash printed by the host (stderr) | SHA-256 of the file here | Bytes |
| --- | --- | --- | --- | --- |
| `snapshot-1.txt` | 2027-01-02T05:54:29Z | `8132b77fd70ad11ed4c0ae86b4bc8c799f9185a5cbe565768332a24e008a9845` | `8132b77fd70ad11ed4c0ae86b4bc8c799f9185a5cbe565768332a24e008a9845` (same) | 10851 |
| `snapshot-2.txt` | 2027-01-02T06:00:33Z | `188cc8b881827cdb1ed6eb94853948d1bf8e13a0ced632153d5d6aff9976ab65` | `188cc8b881827cdb1ed6eb94853948d1bf8e13a0ced632153d5d6aff9976ab65` (same) | 10851 |
| `snapshot-3.txt` | 2027-01-02T06:27:35Z | `aec831268ea92c05dc9092417daa2e4e29feac7871d2373480b82147828ff4eb` | `aec831268ea92c05dc9092417daa2e4e29feac7871d2373480b82147828ff4eb` (same) | 11028 |
| `snapshot-4.txt` | 2027-01-02T06:52:15Z | `43fbe968bd4d22d0d2ced9cee1ea01b1dcc0335dedbc029192263d20edbb1ac3` | `43fbe968bd4d22d0d2ced9cee1ea01b1dcc0335dedbc029192263d20edbb1ac3` (same) | 10851 |

`cronaudit.py` as sent: SHA-256 `094070039def3b74c77ebdd450e89d2d44dcb431f58994ab387b54054d71ff11`.

## 2. The container before and after

```
$ sudo docker inspect -f "StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}} Pid={{.State.Pid}}" postfiatd; date -u +%FT%TZ
before: StartedAt=2026-12-03T18:14:35.702681874Z RestartCount=0 Pid=1178   at 2027-01-02T05:54:27Z
after:  StartedAt=2026-12-03T18:14:35.702681874Z RestartCount=0 Pid=1178   at 2027-01-02T06:52:19Z
```

## 3. What the analyzer prints for the last snapshot

```
$ python3 cronaudit.py analyze sample-run/snapshot-4.txt
cronaudit analyze v1
snapshot time: 2027-01-02T06:52:15Z  complete: yes
packages: cron 3.0pl1-184ubuntu2, debianutils 5.17build1, logrotate 3.21.0-2build1
time zone: localtime -> /usr/share/zoneinfo/Etc/UTC, /etc/timezone Etc/UTC
processes in the container's cgroup: postfiatd (pid 1178, parent 1154, started 2026-12-03T18:14:36Z), cron (pid 1320, parent 1178, started 2026-12-03T18:14:36Z)

crontab files read by cron: /etc/crontab, /etc/cron.d/e2scrub_all, /etc/cron.d/postfiatd-logrotate
  ignored by cron: /etc/cron.d/.placeholder (name has characters other than letters, digits, _ and -; 0 job line(s) inside)

jobs:
J1  /etc/crontab:19  schedule '17 * * * *'  user root
    command: cd / && run-parts --report /etc/cron.hourly
    fires: 24 in the next 24 h, 168 in the next 7 days; next: 2027-01-02T07:17:00Z, 2027-01-02T08:17:00Z, 2027-01-02T09:17:00Z
    run-parts skips /etc/cron.hourly/.placeholder (name)
    run-parts /etc/cron.hourly: no script would run
J2  /etc/crontab:20  schedule '25 6 * * *'  user root
    command: test -x /usr/sbin/anacron || { cd / && run-parts --report /etc/cron.daily; }
    fires: 1 in the next 24 h, 7 in the next 7 days; next: 2027-01-03T06:25:00Z, 2027-01-04T06:25:00Z, 2027-01-05T06:25:00Z
    guard: /usr/sbin/anacron is absent, so the rest of the line runs
    run-parts skips /etc/cron.daily/.placeholder (name)
    runs /etc/cron.daily/apt-compat
    runs /etc/cron.daily/dpkg
    runs /etc/cron.daily/logrotate
J3  /etc/crontab:21  schedule '47 6 * * 7'  user root
    command: test -x /usr/sbin/anacron || { cd / && run-parts --report /etc/cron.weekly; }
    fires: 1 in the next 24 h, 1 in the next 7 days; next: 2027-01-03T06:47:00Z
    guard: /usr/sbin/anacron is absent, so the rest of the line runs
    run-parts skips /etc/cron.weekly/.placeholder (name)
    run-parts /etc/cron.weekly: no script would run
J4  /etc/crontab:22  schedule '52 6 1 * *'  user root
    command: test -x /usr/sbin/anacron || { cd / && run-parts --report /etc/cron.monthly; }
    fires: 0 in the next 24 h, 0 in the next 7 days; next: 2027-02-01T06:52:00Z
    guard: /usr/sbin/anacron is absent, so the rest of the line runs
    run-parts skips /etc/cron.monthly/.placeholder (name)
    run-parts /etc/cron.monthly: no script would run
J5  /etc/cron.d/e2scrub_all:1  schedule '30 3 * * 0'  user root
    command: test -e /run/systemd/system || SERVICE_MODE=1 /usr/lib/x86_64-linux-gnu/e2fsprogs/e2scrub_all_cron
    fires: 1 in the next 24 h, 1 in the next 7 days; next: 2027-01-03T03:30:00Z
    guard: /run/systemd/system is absent, so the rest of the line runs
J6  /etc/cron.d/e2scrub_all:2  schedule '10 3 * * *'  user root
    command: test -e /run/systemd/system || SERVICE_MODE=1 /sbin/e2scrub_all -A -r
    fires: 1 in the next 24 h, 7 in the next 7 days; next: 2027-01-03T03:10:00Z, 2027-01-04T03:10:00Z, 2027-01-05T03:10:00Z
    guard: /run/systemd/system is absent, so the rest of the line runs
J7  /etc/cron.d/postfiatd-logrotate:1  schedule '0 * * * *'  user root
    command: /usr/sbin/logrotate -s /var/log/postfiatd/.logrotate.status /etc/logrotate.d/postfiatd
    fires: 24 in the next 24 h, 168 in the next 7 days; next: 2027-01-02T07:00:00Z, 2027-01-02T08:00:00Z, 2027-01-02T09:00:00Z

logrotate invocations:
L1  by J2 (/etc/cron.daily/logrotate, schedule '25 6 * * *')  config /etc/logrotate.conf  state /var/lib/logrotate/status
    /var/log/alternatives.log  [/etc/logrotate.d/alternatives]  monthly, rotate 12, compress (delayed)
    /var/log/apt/term.log  [/etc/logrotate.d/apt]  monthly, rotate 12, compress
    /var/log/apt/history.log  [/etc/logrotate.d/apt]  monthly, rotate 12, compress
    /var/log/btmp  [/etc/logrotate.d/btmp]  monthly, rotate 1
    /var/log/dpkg.log  [/etc/logrotate.d/dpkg]  monthly, rotate 12, compress (delayed)
    /var/log/postfiatd/debug.log  [/etc/logrotate.d/postfiatd]  size 100M, rotate 5, copytruncate, compress (delayed)
    /var/log/wtmp  [/etc/logrotate.d/wtmp]  monthly, rotate 1
L2  by J7 (J7, schedule '0 * * * *')  config /etc/logrotate.d/postfiatd  state /var/log/postfiatd/.logrotate.status
    /var/log/postfiatd/debug.log  [/etc/logrotate.d/postfiatd]  size 100M, rotate 5, copytruncate, compress (delayed)

node log: /var/log/postfiatd/debug.log
log directory /var/log/postfiatd:
    .logrotate.status                                  75 bytes  modified 2027-01-02T06:00:01Z
    debug.log                                    86687144 bytes  modified 2027-01-02T06:52:15Z
    debug.log-20261231-120001.gz                  7505385 bytes  modified 2026-12-31T12:00:03Z
    debug.log-20261231-210001.gz                  7439299 bytes  modified 2026-12-31T21:00:03Z
    debug.log-20270101-060001.gz                  7349859 bytes  modified 2027-01-01T06:00:03Z
    debug.log-20270101-150001.gz                  7271792 bytes  modified 2027-01-01T15:00:03Z
    debug.log-20270102-000001                   114988396 bytes  modified 2027-01-02T00:00:03Z
rotated copies of the node log: 5
    debug.log-20261231-120001.gz  name time 2026-12-31T12:00:01Z  second 1 of its minute  last write +2 s  fits L2
    debug.log-20261231-210001.gz  name time 2026-12-31T21:00:01Z  second 1 of its minute  last write +2 s  fits L2
    debug.log-20270101-060001.gz  name time 2027-01-01T06:00:01Z  second 1 of its minute  last write +2 s  fits L2
    debug.log-20270101-150001.gz  name time 2027-01-01T15:00:01Z  second 1 of its minute  last write +2 s  fits L2
    debug.log-20270102-000001  name time 2027-01-02T00:00:01Z  second 1 of its minute  last write +2 s  fits L2
    time between rotations (s): 32400 32400 32400 32400
    live log: 86687144 bytes, 24734 s after the last rotation: 3504.8 bytes/s (derived)
    threshold 104857600 bytes would be crossed about 2027-01-02T08:18:39Z; first covering run after that: 2027-01-02T09:00:00Z (derived, assumes the rate holds)
    bytes held by the live log and its rotated copies: 231241875
L1 state file /var/lib/logrotate/status: 7 entries, modified 2027-01-02T06:51:22Z
    "/var/log/dpkg.log" 2026-12-1-6:26:36
    "/var/log/apt/term.log" 2026-12-1-6:26:36
    "/var/log/apt/history.log" 2026-12-1-6:26:36
    "/var/log/alternatives.log" 2026-12-1-6:26:36
    "/var/log/wtmp" 2026-11-28-6:0:0
    "/var/log/postfiatd/debug.log" 2026-11-28-6:0:0
    "/var/log/btmp" 2027-1-1-6:25:31
L2 state file /var/log/postfiatd/.logrotate.status: 1 entries, modified 2027-01-02T06:00:01Z
    "/var/log/postfiatd/debug.log" 2027-1-2-0:0:1

checks:
OK      timezone               container clock setting is UTC; fire times below are UTC
OK      cron-running           1 cron daemon process(es) in the container
OK      crontab-parse          7 job line(s) in 3 file(s), all parse
OK      crond-ignored-files    no job line sits in a file cron skips
OK      commands-exist         every command the jobs name exists and is executable
OK      node-impact            no job line, script or logrotate script signals, stops or restarts a process
OK      node-log-reopen        copytruncate (copy, then truncate in place; the node keeps its descriptor)
WARN    double-coverage        the node log is rotated by 2 separate logrotate runs with state files L1=/var/lib/logrotate/status, L2=/var/log/postfiatd/.logrotate.status
OK      dead-jobs              no job is switched off by its own guard
OK      overlap                no minute in the next 7 days starts more than one job
OK      rotation-on-schedule   all 5 rotated copies carry a name time inside a minute in which a covering logrotate run fires
OK      retention              5 rotated copies, rule keeps 5
OK      state-files            L1: state file lists every existing log it was probed for (7); L2: state file lists every existing log it was probed for (1)
summary: 12 OK, 1 WARN, 0 FAIL, 0 UNKNOWN
redactions made by the collector: 0
```

The same output is in `sample-run/analysis-N.txt` for every snapshot.

## 4. What changed between the snapshots

```
$ for f in sample-run/snapshot-?.txt; do echo "== $f"; grep -E '^T |^X /var/lib/logrotate/status |^X /var/log/postfiatd/\.logrotate\.status |^X /var/log/postfiatd/debug\.log ' $f | sort -u; done
== sample-run/snapshot-1.txt
T 1798869269 2027-01-02T05:54:29Z
X /var/lib/logrotate/status f 0640 0 314 1798784731
X /var/log/postfiatd/.logrotate.status f 0640 0 75 1798866001
X /var/log/postfiatd/debug.log f 0644 0 74743190 1798869269
== sample-run/snapshot-2.txt
T 1798869633 2027-01-02T06:00:33Z
X /var/lib/logrotate/status f 0640 0 314 1798784731
X /var/log/postfiatd/.logrotate.status f 0640 0 75 1798869601
X /var/log/postfiatd/debug.log f 0644 0 76014959 1798869633
== sample-run/snapshot-3.txt
T 1798871255 2027-01-02T06:27:35Z
X /var/lib/logrotate/status f 0640 0 314 1798784731
X /var/log/postfiatd/.logrotate.status f 0640 0 75 1798869601
X /var/log/postfiatd/debug.log f 0644 0 81634596 1798871255
== sample-run/snapshot-4.txt
T 1798872735 2027-01-02T06:52:15Z
X /var/lib/logrotate/status f 0640 0 314 1798872682
X /var/log/postfiatd/.logrotate.status f 0640 0 75 1798869601
X /var/log/postfiatd/debug.log f 0644 0 86687144 1798872735
```

## 5. Every job, and what shows that it runs

Seven job lines in three files, all as root. "Child counters" are the cron daemon's counters of
finished children (`cminflt`, `cutime`, `cstime` in `/proc/PID/stat`), read five times in
[`cron-children.txt`](cron-children.txt).

| Job | Where | Schedule (UTC) | What it does here | Evidence that it ran |
| --- | --- | --- | --- | --- |
| J1 | `/etc/crontab:19` | `17 * * * *`, 24 a day | `run-parts /etc/cron.hourly`: nothing to run, the directory holds only `.placeholder` | Child counters rose between 06:00:55 and 06:17:45 (+412 faults, +1 tick) and J1 at 06:17 is the only job scheduled in that interval |
| J2 | `/etc/crontab:20` | `25 6 * * *`, once a day | `run-parts /etc/cron.daily`: `apt-compat`, `dpkg`, `logrotate` (run L1 over `/etc/logrotate.conf`) | Seen running: snapshot 3 (06:27:35) lists `cron`, `sh`, `run-parts`, `apt-compat`, `sleep`, all started 06:25:01; L1's state file was rewritten at 06:51:22 (snapshot 4); child counters +3,955 faults, +2 and +4 ticks between 06:27:37 and 06:52:17 |
| J3 | `/etc/crontab:21` | `47 6 * * 7`, Sundays | `run-parts /etc/cron.weekly`: nothing to run | Not observed (next 2027-01-03T06:47) |
| J4 | `/etc/crontab:22` | `52 6 1 * *`, monthly | `run-parts /etc/cron.monthly`: nothing to run | Not observed (next 2027-02-01T06:52) |
| J5 | `/etc/cron.d/e2scrub_all:1` | `30 3 * * 0`, Sundays | `e2scrub_all_cron` (from the e2fsprogs package); its guard lets it run because `/run/systemd/system` does not exist | Not observed (next 2027-01-03T03:30); leaves nothing the snapshot shows |
| J6 | `/etc/cron.d/e2scrub_all:2` | `10 3 * * *`, once a day | `/sbin/e2scrub_all -A -r`, same guard | Not observed (next 2027-01-03T03:10); leaves nothing the snapshot shows |
| J7 | `/etc/cron.d/postfiatd-logrotate:1` | `0 * * * *`, 24 a day | logrotate on the node's rule only (run L2), state file in the log directory | L2's state file time went from 05:00:01 (snapshot 1) to 06:00:01 (snapshot 2); child counters +467 faults, +1 tick between 05:55:05 and 06:00:55; five rotated copies named at second 1 of a full hour |

The cron daemon itself started at 2026-12-03T18:14:36Z, the second after the container's
`StartedAt`, as a child of the node process. The container's time zone is UTC.

## 6. Findings

1. **The node's log is rotated on schedule by the image's hourly job.** The five rotated copies
   carry name times 12:00:01, 21:00:01 (Dec 31), 06:00:01, 15:00:01 (Jan 1) and 00:00:01 (Jan 2):
   each in a minute in which J7 fires, and exactly 32,400 s (9 h) apart four times. Check
   `rotation-on-schedule` is OK.
2. **The hourly job runs every hour and rotates only when the log is over 100 MiB.** At 06:00:01
   it rewrote its state file and left the log alone (76,014,959 bytes at 06:00:33, below
   104,857,600). Derived, not observed: at the 3,504.8 bytes/s since the last rotation the limit
   is crossed at about 08:18, so the next copy should be `debug.log-20270102-090001`.
3. **A rotated copy is larger than the limit**, because the size is tested once an hour: the
   newest copy is 114,988,396 bytes, 10,130,796 bytes (9.66 %) over.
4. **Copy-then-truncate takes about two seconds and shows no hole at the seam.** Every copy's
   last write is 2 s after its name time (whole seconds). At the newest rotation the last line
   of the copy is stamped 00:00:03.015979252 and the first line of the live log
   00:00:03.237624197: 0.2216 s apart, like the next two gaps in the live log (0.2296 s and
   0.2122 s). That is no sign of lost lines; it cannot show that none was lost. The node needs
   no signal: it opens the log in append mode (R19).
5. **A second logrotate run covers the same log (WARN `double-coverage`), and has never rotated
   it.** The stock daily job (J2) runs logrotate over `/etc/logrotate.conf`, which includes
   `/etc/logrotate.d` and with it the node's rule. Its state file lists `debug.log` with
   `2026-11-28-6:0:0` in all four snapshots, also after today's run: the hour it first saw the
   log (R12), never a rotation since. Today it ran at 06:51:22, when the log was between 81,634,596 bytes (06:27:35) and
   86,687,144 bytes (06:52:15), below the limit.
   It would rotate the log only on a day when the log passes 100 MiB after the last hourly run
   and before the daily run gets to it (derived); the copy would then carry a name time that is
   not a full hour. Both runs apply the same rule, so retention would be the same. Nothing to
   fix on a validator; for the image it is a choice (for example keeping the node's rule file
   outside `/etc/logrotate.d`). No upstream issue was filed.
6. **The daily job's moment is random by design, and was predicted to the second today.** The
   stock `apt-compat` script sleeps a random time before anything else (`RandomSleep`, 1,800 s
   unless configured, per the script text in the snapshot). At 06:27:52 the process list showed
   `sleep 1581`, started 06:25:01 ([`daily-job-processes.txt`](daily-job-processes.txt));
   06:25:01 + 1,581 s = 06:51:22, and snapshot 4 shows L1's state file written at 06:51:22.
   The two earlier run times the files still show are 06:26:36 (Dec 1) and 06:25:31 (Jan 1).
   While it sleeps, the job keeps five extra processes in the container (26 minutes today).
7. **Three of the seven job lines have nothing to run** (J1, J3, J4: directories with only a
   placeholder), and J1 still starts a shell and `run-parts` 24 times a day. Whether the two
   file system scrub jobs (J5, J6) do anything in a container was not examined.
8. **What the daily apt script did was not examined.** The image sets
   `APT::Periodic::Enable "0";`; the script it ends in (`apt.systemd.daily`) is not in the
   snapshot. `/var/log/apt/history.log` is empty and was last touched at the Dec 1 rotation
   (2026-12-01T06:26:36Z), so no package action has been logged since then.
9. **Nothing scheduled touches the node.** No job line, script or logrotate script signals,
   stops or restarts a process; every command named exists; no file in `/etc/cron.d` is
   skipped while holding a job. Twelve checks OK, one WARN (finding 5), none FAIL or UNKNOWN,
   the same in all four snapshots.
10. **Retention and disk.** The rule keeps five copies and five are present. At snapshot 4 the
    live log and its copies hold 231,241,875 bytes, of which 114,988,396 is the newest copy,
    left uncompressed until the next rotation (`delaycompress`); the four compressed copies are
    7.27 to 7.51 MB each. With one copy per 9 h (derived) the copies reach back about 52 hours.

## 7. Open points

- What `e2scrub_all` does in this container at 03:10 each day (its text and any trace).
- Whether `apt.systemd.daily` does anything with `APT::Periodic::Enable "0"` (its text).
- Whether the forced rotation at container start (R17) leaves a copy with an odd name time:
  none of the five copies present is from a start.

## 8. Which checks turn UNKNOWN when an input is missing

From `python3 selftest.py --ablation-table`: one input at a time is taken out of the all-OK
fixture `fixtures/base.txt`. The expected verdicts are written by hand in `selftest.py`.

| Input removed from fixtures/base.txt | Checks that become UNKNOWN | Others |
| --- | --- | --- |
| time zone lines | rotation-on-schedule, timezone | OK |
| process list | cron-running | OK |
| run-parts lookup | commands-exist | OK |
| probe of the anacron guard | dead-jobs | OK |
| listing of /etc/cron.daily | commands-exist, dead-jobs, node-impact | OK |
| content of a script that runs | commands-exist, dead-jobs, node-impact | OK |
| the node's logrotate rule file | double-coverage, node-log-reopen, retention, rotation-on-schedule, state-files | OK |
| listing of the log directory | retention, rotation-on-schedule, state-files | OK |
| the state file | state-files | OK |
| the time line | overlap | OK |
| probe of a script's command | commands-exist | OK |
| probe of the logrotate binary | commands-exist | OK |

## 9. Tests

```
$ python3 selftest.py
selftest: 286 passed, 0 failed
$ python3 mutate.py | tail -n 1        # full list in sample-run/mutants.txt
mutants: 106 KILLED
$ sh crosscheck.sh fixtures/base.txt
awk : jobs=2 runnable=1 crons=1 copies=2 bytes=27900000
tool: jobs=2 runnable=1 crons=1 copies=2 bytes=27900000
crosscheck: MATCH
$ sh crosscheck.sh fixtures/bad.txt
awk : jobs=6 runnable=0 crons=0 copies=3 bytes=3700
tool: jobs=6 runnable=0 crons=0 copies=3 bytes=3700
crosscheck: MATCH
$ sh crosscheck.sh sample-run/snapshot-1.txt
awk : jobs=7 runnable=3 crons=1 copies=5 bytes=219297921
tool: jobs=7 runnable=3 crons=1 copies=5 bytes=219297921
crosscheck: MATCH
$ sh crosscheck.sh sample-run/snapshot-2.txt
awk : jobs=7 runnable=3 crons=1 copies=5 bytes=220569690
tool: jobs=7 runnable=3 crons=1 copies=5 bytes=220569690
crosscheck: MATCH
$ sh crosscheck.sh sample-run/snapshot-3.txt
awk : jobs=7 runnable=3 crons=2 copies=5 bytes=226189327
tool: jobs=7 runnable=3 crons=2 copies=5 bytes=226189327
crosscheck: MATCH
$ sh crosscheck.sh sample-run/snapshot-4.txt
awk : jobs=7 runnable=3 crons=1 copies=5 bytes=231241875
tool: jobs=7 runnable=3 crons=1 copies=5 bytes=231241875
crosscheck: MATCH
$ python3 refcheck.py | tail -n 1       # full list in sample-run/refcheck.txt
references: 21 checked, 0 not confirmed
```

## 10. Limits and deviations

- The live part is self-attested (see the top of this report).
- Job activity is inferred from what jobs leave behind (state file times, rotated file names,
  file times in `/var/log`). No job was watched while it ran, and no process accounting was used.
- The tool reads shell by pattern. On this container every guard is of a form it understands;
  the body of `apt-compat` (functions, a random sleep) is not interpreted, and what this report
  says about it comes from reading the script in the snapshot, stated as such.
- Whether the two file system scrub jobs (J5, J6) do anything in a container is not examined:
  the tool shows that their commands exist and that their guard lets them run, nothing more.
- The side check of the rotation seam (`seam.txt`) is not part of the tool. It read the first 35
  characters of a few log lines (time stamps); no other log content was read or kept.
- One extra file was read with `--extra`: `/etc/apt/apt.conf.d/docker-disable-periodic-update`
  (one line), because the daily apt script depends on it.
- Snapshots taken while the tool was being written (two, at 05:32 and 05:41 UTC) were made with
  earlier revisions of the file and are not published; the published snapshots were all made
  with the final file, whose hash is in section 1.
- The task text asks for an "awk/jq cross-check": it is done with awk only (`crosscheck.sh`).
- Cron's rules are taken from Debian's manual pages for cron 3.0pl1-162 and from the source of
  3.0pl1-184; the container has 3.0pl1-184ubuntu2, whose Ubuntu patches were not read.
- Nothing was changed on the validator as a result of this run.
- [`host-commands.txt`](host-commands.txt) lists every command this work sent to the host. None
  writes there and none starts a command in the container. Two things outside this work do start
  `curl` in the container with `docker exec`: the host's own monitoring (several times a minute,
  in place long before), and the operator's routine health report, run once at 05:23:51 UTC before
  this task was requested. Neither was used for this report.

## 11. Privacy and files

The snapshots hold no address, key or account. The collector's own count of replacements is 0
in every snapshot (`R 0`). The whole folder was scanned before publishing with the repository's
two scrub patterns (key-like strings, IPv4 addresses, local names and paths, mail addresses,
tokens). The one match is line 35 of `cronaudit.py`, where the word for a hidden value stands in
the collector's own replacement pattern. The made-up address and key in `selftest.py` that prove
the replacement are put together at run time, so the scan does not meet them.

`MANIFEST.sha256` (one level up) lists every other file of this tool's folder with its SHA-256;
`shasum -a 256 -c MANIFEST.sha256` checks them.
