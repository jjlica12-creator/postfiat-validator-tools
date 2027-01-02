# What runs on a timer inside a validator's container

A note for operators who run `postfiatd` in Docker, with a read-only tool
(`cronaudit.py`) that answers the question for a running container.

Every statement below that rests on a manual page or on source code carries a
reference id (R01 to R21). The ids are rows of [`refs.tsv`](refs.tsv): a URL and the
text that must be found there. `python3 refcheck.py` fetches each page and looks for
that text. Statements marked *derived* follow from the files but were not observed
happening.

## 1. Why there is a cron daemon in the container at all

The postfiatd image (checked at tag v1.0.9) installs the distribution's `cron` and
`logrotate` packages (R15) and writes one job of its own into `/etc/cron.d`: logrotate
once an hour for the node's `debug.log`, with its state file in the log directory
(R14). The entrypoint script starts `cron` and then replaces itself with the node
(R16), which is why `cron` shows up as a child of the node process. Before starting
the node, the entrypoint also rotates the log once by force, or truncates it when it
is larger than 500 MB (R17). That step happens only when the container starts, so it
is not a scheduled job and the tool does not list it.

Installing the packages brings their stock jobs with them. On an Ubuntu base these are
the `run-parts` lines of `/etc/crontab` (hourly, daily, weekly, monthly), whatever the
installed packages dropped into `/etc/cron.daily` and `/etc/cron.d`, and the stock
`/etc/logrotate.conf` with its `include /etc/logrotate.d`. Nobody chose these jobs for
a validator; they are there because the packages are. The tool lists them so that an
operator can see them.

## 2. How cron decides what to run

- Cron reads `/etc/crontab`, the files in `/etc/cron.d` and the per-user files in its
  spool directory. System files have a user field before the command; user files do
  not.
- A file in `/etc/cron.d` is read only if it is owned by root and not writable by group
  or other (R05), and only if its name consists of letters, digits, underscores and
  hyphens (R06). A file called `backup.sh` or `job.disabled` is silently skipped.
- `run-parts` applies the same name rule to scripts in `/etc/cron.daily` and its
  siblings (R07), and runs only files that are executable.
- Day of month and day of week: when both are restricted, the job runs when either
  matches (R01). "Restricted" is decided by the first character of the field (R03,
  R04), so `*/2` in the day-of-month field still counts as a star. Steps apply to
  ranges (R02).
- Cron uses the container's local time. A container whose time zone is not UTC fires
  at other UTC times than the crontab suggests.
- Stock lines are often guarded: `test -x /usr/sbin/anacron || ...` leaves the job to
  anacron when it is installed, and many package scripts start with
  `if [ -d /run/systemd/system ]; then exit 0; fi`, which makes them do nothing on a
  host with systemd and do their work in a container without it.

## 3. How logrotate treats the node's log

- `size N` rotates a log only when it has grown beyond N (R10), and that is tested
  only when logrotate runs. With an hourly job the log is therefore rotated at the
  first full hour after it crosses the limit, and the rotated copy is larger than N
  by whatever was written in between.
- `copytruncate` copies the log and then truncates the original in place. The manual
  warns that lines written between the copy and the truncation can be lost (R08). The
  node opens its log in append mode (R19), so after the truncation it goes on writing
  at the new end of the file and needs no signal.
- The other way is to rename the log and ask the node to reopen it: the admin command
  `logrotate` (R21) closes and reopens the log file (R20). A rule that renames the
  log and does neither leaves the node writing into the renamed file.
- `delaycompress` keeps the newest rotated copy uncompressed until the next rotation
  (R09).
- logrotate keeps a state file per run. Every existing log a run looks at gets an
  entry, rotated or not (R11). A new entry carries the date and hour at which the log
  was first seen, with minutes and seconds zero (R12), so an entry like `6:0:0` that
  never changes means "seen, never rotated by this run".
- An `include` of a directory reads every file in it except those with certain endings
  such as `.dpkg-old` or `.disabled` (R13).

## 4. One log, two logrotate runs (derived)

The image's hourly job runs logrotate on the node's rule file only, with its own state
file (R14). The stock daily job runs logrotate on `/etc/logrotate.conf`, which includes
the whole of `/etc/logrotate.d` and therefore the node's rule as well, with the default
state file. Both runs apply the same rule (R18) to the same log. Consequences, derived
from the files and not observed: if the log is over the size limit at the moment the
daily job gets to it, the daily run rotates it, at a time that is not a full hour;
retention is unaffected because both runs count the same rotated files. The tool
reports this as a WARN (`double-coverage`) and shows both state files, so one can see
whether the second run ever rotated the log.

## 5. The tool

```
# on the validator host, nothing is written there and nothing is started in the container
ssh validator-host 'sudo python3 - collect --pid $(sudo docker inspect -f "{{.State.Pid}}" postfiatd)' \
    < cronaudit.py > snapshot.txt 2> snapshot.host_sha256.err

# anywhere, offline
python3 cronaudit.py analyze snapshot.txt [--node-log /var/log/postfiatd/debug.log]
sh crosscheck.sh snapshot.txt            # recount of five figures with awk only
python3 selftest.py                      # fixtures, missing-input cases, collector on a made-up tree
python3 mutate.py                        # every change in mutants.txt must make the self-test fail
python3 refcheck.py                      # the references of this note (needs network)
```

`collect` reads through `/proc/PID/root`: `/etc/crontab`, `/etc/cron.d`, the user
crontab directory, the four `run-parts` directories, `/etc/logrotate.conf`,
`/etc/logrotate.d`, the state files the jobs name, the time zone setting, the versions
of the cron and logrotate packages, and the names, sizes, modes and times (not the
content) of the log directories the rules mention. It checks whether each path a job
names exists, lists the processes of the container's cgroup, and replaces anything
that looks like a key, an address or a password before printing. Links are followed
inside the container's root only. The SHA-256 of what it printed goes to stderr.

`analyze` prints every job with its schedule, its next fire times and how often it
fires, what `run-parts` would really run, every logrotate run with the rules it
applies, the rotated copies of the node's log against the schedule, and thirteen
checks:

| Check | OK | WARN | FAIL | UNKNOWN when |
| --- | --- | --- | --- | --- |
| `timezone` | container setting is UTC | another zone | | no setting in the snapshot |
| `cron-running` | a cron process is in the container | | job files but no daemon | no process list |
| `crontab-parse` | every job line parses | | a line cron cannot use | no crontab in the snapshot |
| `crond-ignored-files` | no job line in a skipped file | job lines in a file cron skips (name, owner, mode) | | no `/etc/cron.d` listing |
| `commands-exist` | every command named exists and is executable | | a command is missing | a path was not probed or a script was not read |
| `node-impact` | nothing signals, stops or restarts a process | something does, node not named | the node (or pid 1) is the target | a script or directory listing is missing |
| `node-log-reopen` | `copytruncate`, or a `postrotate` that asks the node to reopen | no scheduled run covers the node's log | the rule renames the log and nothing reopens it | rule files missing |
| `double-coverage` | one run covers the node's log | more than one | | rule files missing |
| `dead-jobs` | no job is switched off by its guard | a job or script never does anything here | | a guard target, listing or script is missing |
| `overlap` | no minute starts two jobs in the next 7 days | some do | | no time line or no job |
| `rotation-on-schedule` | every rotated copy's name time lies in a minute in which a covering run fires | a copy fits no run | | no copies, no time of day in the names, or zone not UTC |
| `retention` | copies present do not exceed `rotate N` | more copies than N | | no listing or no `rotate` |
| `state-files` | each run's state file lists every existing log it covers | a covered log is not listed | | state file or log listing missing |

A missing input never gives OK for a check that needs it; `selftest.py
--ablation-table` prints which checks turn UNKNOWN for each input taken away from the
all-OK fixture.

## 6. Limits

- The tool reads files; it does not watch jobs run. "Fires 24 times a day" is computed
  from the schedule. Evidence that a job ran comes from what it leaves behind: state
  file times and rotated file names.
- Shell is matched by pattern, not interpreted. Guards of the two common forms are
  understood; anything else is treated as running. A command hidden behind a variable,
  `eval` or a script called by a script is not followed.
- Whether a stock job has any effect in a container (for example a file system
  scrubber with no volumes to scrub) cannot be told from its files.
- The copy-then-truncate gap is not measured. "Last write" of a rotated copy minus its
  name time bounds how long the copy took, in whole seconds.
- Cron rules are those of Debian's cron 3.0pl1 (the manual pages cited are Debian
  bookworm's, 3.0pl1-162; the source lines are from 3.0pl1-184). Other cron
  implementations differ in details such as file-name rules.
- A snapshot from someone else's host is only as good as that host's word: the hash on
  stderr shows the file was not changed afterwards, not that the host was honest.
