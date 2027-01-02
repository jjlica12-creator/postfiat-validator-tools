#!/usr/bin/env python3
"""Self-test for cronaudit.py. Expected values are written here or in
fixtures/*.expected.txt by hand; none is taken from the module under test."""
import sys
sys.dont_write_bytecode = True
import calendar
import hashlib
import importlib.util
import io
import os
import shutil
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MOD = os.environ.get("CRONAUDIT_MODULE", os.path.join(HERE, "cronaudit.py"))
spec = importlib.util.spec_from_file_location("cronaudit_under_test", MOD)
ca = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ca)

passed = failed = 0
QUIET = "--quiet" in sys.argv


def ok(name, cond):
    global passed, failed
    if cond:
        passed += 1
    else:
        failed += 1
        print("FAIL " + name)


def eq(name, got, want):
    ok(name, got == want)
    if got != want and not QUIET:
        print("     got  %r\n     want %r" % (got, want))


def fixture(n):
    with open(os.path.join(HERE, "fixtures", n)) as f:
        return f.read()


def verdicts(text, **kw):
    try:
        return dict((c[0], c[1]) for c in ca.analyze(text, **kw)[1])
    except Exception as e:  # a crash is a failed expectation, not a stopped test run
        return {"crash": repr(e)}


def out(text, **kw):
    try:
        return ca.analyze(text, **kw)[0]
    except Exception as e:
        return "crash " + repr(e)


ORDER = ["timezone", "cron-running", "crontab-parse", "crond-ignored-files", "commands-exist", "node-impact",
         "node-log-reopen", "double-coverage", "dead-jobs", "overlap", "rotation-on-schedule", "retention",
         "state-files"]

# ---- 1. fixtures against hand-written expected lines
for name in ("base", "bad", "mini"):
    o = out(fixture(name + ".txt"))
    exp = [l for l in fixture(name + ".expected.txt").split("\n") if l and not l.startswith("#")]
    for l in exp:
        ok("%s: expected line present: %s" % (name, l.strip()[:60]), l in o)
    want_seq = [l.split()[1] + "=" + l.split()[0] for l in exp if l.split()[0] in ("OK", "WARN", "FAIL", "UNKNOWN") and len(l.split()) > 1]
    got_seq = [l.split()[1] + "=" + l.split()[0] for l in o.split("\n") if l[:7].strip() in ("OK", "WARN", "FAIL", "UNKNOWN") and len(l.split()) > 1]
    eq(name + ": check sequence", got_seq, want_seq)
    eq(name + ": thirteen checks in the documented order", [x.split("=")[0] for x in got_seq], ORDER)
ok("bad: taboo extension file is not read", "old.log" not in out(fixture("bad.txt")))
ok("bad: exit status counts FAIL", any(v == "FAIL" for v in verdicts(fixture("bad.txt")).values()))
BASE = fixture("base.txt")


# ---- helpers that edit a snapshot
def drop_lines(text, pred):
    return "\n".join(l for l in text.split("\n") if not pred(l)) + ("\n" if not text.endswith("\n\n") else "")


def drop_file(text, path):
    L = text.split("\n")
    o = []
    i = 0
    while i < len(L):
        if L[i].startswith("F %s " % path):
            i += 1 + int(L[i].split()[2])
            continue
        o.append(L[i])
        i += 1
    return "\n".join(o)


def drop_dir(text, path):
    L = text.split("\n")
    o = []
    i = 0
    while i < len(L):
        if L[i].startswith("D %s " % path):
            while L[i] != "E":
                i += 1
            i += 1
            continue
        o.append(L[i])
        i += 1
    return "\n".join(o)


def set_file(text, path, lines):
    L = text.split("\n")
    o = []
    i = 0
    done = False
    while i < len(L):
        if L[i].startswith("F %s " % path):
            i += 1 + int(L[i].split()[2])
            o.append("F %s %d" % (path, len(lines)))
            o += ["| " + x for x in lines]
            done = True
            continue
        o.append(L[i])
        i += 1
    assert done, path
    return "\n".join(o)


def sub(text, a, b):
    assert text.count(a) == 1, (a, text.count(a))
    return text.replace(a, b)


def expect(name, text, changed):
    want = dict((k, "OK") for k in ORDER)
    want.update(changed)
    eq(name, verdicts(text), want)


# ---- 2. one input removed from the all-OK fixture: the checks that need it say UNKNOWN
ABL = [
    ("time zone lines", drop_lines(BASE, lambda l: l.startswith("Z ")), {"timezone": "UNKNOWN", "rotation-on-schedule": "UNKNOWN"}),
    ("process list", drop_lines(BASE, lambda l: l.startswith("C ")), {"cron-running": "UNKNOWN"}),
    ("run-parts lookup", drop_lines(BASE, lambda l: l.startswith("B ")), {"commands-exist": "UNKNOWN"}),
    ("probe of the anacron guard", drop_lines(BASE, lambda l: l.startswith("X /usr/sbin/anacron ")), {"dead-jobs": "UNKNOWN"}),
    ("listing of /etc/cron.daily", drop_file(drop_file(drop_file(drop_dir(BASE, "/etc/cron.daily"), "/etc/cron.daily/cleanup"), "/etc/cron.daily/notes.txt"), "/etc/cron.daily/old"),
     {"commands-exist": "UNKNOWN", "node-impact": "UNKNOWN", "dead-jobs": "UNKNOWN"}),
    ("content of a script that runs", drop_file(BASE, "/etc/cron.daily/cleanup"), {"commands-exist": "UNKNOWN", "node-impact": "UNKNOWN", "dead-jobs": "UNKNOWN"}),
    ("the node's logrotate rule file", drop_file(BASE, "/etc/logrotate.d/postfiatd"),
     {"node-log-reopen": "UNKNOWN", "double-coverage": "UNKNOWN", "rotation-on-schedule": "UNKNOWN", "retention": "UNKNOWN", "state-files": "UNKNOWN"}),
    ("listing of the log directory", drop_dir(BASE, "/var/log/postfiatd"),
     {"rotation-on-schedule": "UNKNOWN", "retention": "UNKNOWN", "state-files": "UNKNOWN"}),
    ("the state file", drop_file(BASE, "/var/log/postfiatd/.state"), {"state-files": "UNKNOWN"}),
    ("the time line", drop_lines(BASE, lambda l: l.startswith("T ")), {"overlap": "UNKNOWN"}),
    ("probe of a script's command", drop_lines(BASE, lambda l: l.startswith("X /usr/bin/find ")), {"commands-exist": "UNKNOWN"}),
    ("probe of the logrotate binary", drop_lines(BASE, lambda l: l.startswith("X /usr/sbin/logrotate ")), {"commands-exist": "UNKNOWN"}),
]
for label, text, changed in ABL:
    expect("ablation: " + label, text, changed)
if "--ablation-table" in sys.argv:
    print("| Input removed from fixtures/base.txt | Checks that become UNKNOWN | Others |")
    print("| --- | --- | --- |")
    for label, text, changed in ABL:
        v = verdicts(text)
        unk = sorted(k for k in v if v[k] == "UNKNOWN")
        rest = sorted(set(v[k] for k in v if v[k] != "UNKNOWN"))
        print("| %s | %s | %s |" % (label, ", ".join(unk), ", ".join(rest)))
eq("empty snapshot: nothing is OK", [v for v in verdicts("").values() if v == "OK"], [])
eq("empty snapshot: thirteen UNKNOWN", sorted(verdicts("").values()), ["UNKNOWN"] * 13)

# ---- 3. one thing changed in the all-OK fixture
expect("two cron processes still OK", sub(BASE, "C 7 1 1796000000 cron", "C 7 1 1796000000 cron\nC 9 1 1796000001 cron"), {})
expect("daemon named crond", sub(BASE, "C 7 1 1796000000 cron", "C 7 1 1796000000 crond"), {})
expect("no daemon", sub(BASE, "C 7 1 1796000000 cron\n", ""), {"cron-running": "FAIL"})
expect("time zone not UTC", sub(sub(BASE, "zoneinfo/Etc/UTC", "zoneinfo/Europe/Dublin"), "Z timezone Etc/UTC", "Z timezone Europe/Dublin"),
       {"timezone": "WARN", "rotation-on-schedule": "UNKNOWN"})
expect("link says UTC, file says otherwise", sub(BASE, "Z timezone Etc/UTC", "Z timezone Europe/Dublin"),
       {"timezone": "WARN", "rotation-on-schedule": "UNKNOWN"})
expect("only the link, UTC", sub(BASE, "Z timezone Etc/UTC", "Z timezone -"), {})
expect("script signals something else", set_file(BASE, "/etc/cron.daily/cleanup", ["#!/bin/sh", "/usr/bin/find /tmp -delete", "pkill -f sleep"]), {"node-impact": "WARN"})
expect("script signals the node", set_file(BASE, "/etc/cron.daily/cleanup", ["#!/bin/sh", "/usr/bin/find /tmp -delete", "killall -HUP postfiatd"]), {"node-impact": "FAIL"})
expect("commented signal is ignored", set_file(BASE, "/etc/cron.daily/cleanup", ["#!/bin/sh", "/usr/bin/find /tmp -delete", "# pkill postfiatd"]), {})
expect("skipped script may say anything", set_file(BASE, "/etc/cron.daily/old", ["pkill postfiatd"]), {})
expect("postrotate kill of pid 1", set_file(BASE, "/etc/logrotate.d/postfiatd", ["/var/log/postfiatd/debug.log {", "size 50M", "rotate 3", "copytruncate", "dateext", "dateformat -%Y%m%d-%H%M%S", "postrotate", "kill -HUP 1", "endscript", "}"]), {"node-impact": "FAIL"})
expect("docker restart in a job", sub(BASE, "| 0 */6 * * * root /usr/sbin/logrotate", "| 1 1 * * * root docker restart web\n| 0 */6 * * * root /usr/sbin/logrotate").replace("F /etc/cron.d/node-logrotate 1", "F /etc/cron.d/node-logrotate 2").replace("B run-parts /usr/bin/run-parts", "B run-parts /usr/bin/run-parts\nB docker /usr/bin/docker"), {"node-impact": "WARN"})
NOCT = ["/var/log/postfiatd/debug.log {", "size 50M", "rotate 3", "compress", "dateext", "dateformat -%Y%m%d-%H%M%S", "}"]
expect("no copytruncate, no postrotate", set_file(BASE, "/etc/logrotate.d/postfiatd", NOCT), {"node-log-reopen": "FAIL"})
expect("copytruncate switched off again", set_file(BASE, "/etc/logrotate.d/postfiatd", NOCT[:3] + ["copytruncate", "nocopytruncate"] + NOCT[3:]), {"node-log-reopen": "FAIL"})
t = set_file(BASE, "/etc/logrotate.d/postfiatd", NOCT[:-1] + ["postrotate", "/usr/local/bin/postfiatd --conf /etc/postfiatd/postfiatd.cfg logrotate", "endscript", "}"])
expect("postrotate asks the node", t, {})
ok("postrotate wording", "postrotate asks the node to close and reopen its log" in out(t))
expect("postrotate does something else", set_file(BASE, "/etc/logrotate.d/postfiatd", NOCT[:-1] + ["postrotate", "/usr/bin/find /tmp", "endscript", "}"]), {"node-log-reopen": "FAIL"})
expect("rule for another log only", set_file(BASE, "/etc/logrotate.d/postfiatd", ["/var/log/other.log {", "rotate 3", "copytruncate", "}"]),
       {"node-log-reopen": "WARN", "rotation-on-schedule": "UNKNOWN", "retention": "UNKNOWN", "state-files": "UNKNOWN"})
expect("wildcard rule covers the node log", set_file(BASE, "/etc/logrotate.d/postfiatd", ["/var/log/postfiatd/*.log {"] + NOCT[1:3] + ["copytruncate"] + NOCT[3:]), {})
expect("two patterns in one rule", set_file(BASE, "/etc/logrotate.d/postfiatd", ["/var/log/x.log /var/log/postfiatd/debug.log {"] + NOCT[1:3] + ["copytruncate"] + NOCT[3:]), {})
expect("brace on its own line", set_file(BASE, "/etc/logrotate.d/postfiatd", ["/var/log/postfiatd/debug.log", "{"] + NOCT[1:3] + ["copytruncate"] + NOCT[3:]), {})
# a second run over the whole configuration
t2 = sub(BASE, "| 0 */6 * * * root /usr/sbin/logrotate", "| 40 4 * * * root /usr/sbin/logrotate /etc/logrotate.conf\n| 0 */6 * * * root /usr/sbin/logrotate").replace("F /etc/cron.d/node-logrotate 1", "F /etc/cron.d/node-logrotate 2")
expect("second run through include", t2, {"double-coverage": "WARN", "state-files": "UNKNOWN"})
ok("second run: inherits global rotate only where the rule has none", "size 50M, rotate 3, copytruncate" in out(t2))
t3 = sub(t2, "F /var/log/postfiatd/.state 2", "F /var/lib/logrotate/status 2\n| logrotate state -- version 2\n| \"/var/log/postfiatd/debug.log\" 2027-1-1-4:0:0\nF /var/log/postfiatd/.state 2")
expect("second run with its own state", t3, {"double-coverage": "WARN"})
expect("state file misses the log", sub(BASE, '| "/var/log/postfiatd/debug.log" 2027-1-2-0:0:2', '| "/var/log/other.log" 2027-1-2-0:0:2'), {"state-files": "WARN"})
# rotated files
expect("a later copy is off schedule", sub(BASE, "debug.log-20270102-000002.gz", "debug.log-20270102-000102.gz"), {"rotation-on-schedule": "WARN"})
ok("off-schedule copy is named", "fits no scheduled logrotate run: debug.log-20270102-000102.gz" in out(sub(BASE, "debug.log-20270102-000002.gz", "debug.log-20270102-000102.gz")))
expect("second 59 of the minute still fits", sub(BASE, "debug.log-20270102-000002.gz", "debug.log-20270102-000059.gz"), {})
expect("hour outside the schedule", sub(BASE, "debug.log-20270101-180002.gz", "debug.log-20270101-170002.gz"), {"rotation-on-schedule": "WARN"})
expect("keeps fewer than present", sub(BASE, "|     rotate 3", "|     rotate 1"), {"retention": "WARN"})
expect("keeps exactly as many", sub(BASE, "|     rotate 3", "|     rotate 2"), {})
expect("no rotate directive", sub(BASE, "|     rotate 3\n", "").replace("F /etc/logrotate.d/postfiatd 8", "F /etc/logrotate.d/postfiatd 7"), {"retention": "UNKNOWN"})
expect("no dateext: time of day unknown", sub(sub(BASE, "|     dateext\n|     dateformat -%Y%m%d-%H%M%S\n", "").replace("F /etc/logrotate.d/postfiatd 8", "F /etc/logrotate.d/postfiatd 6"), "debug.log-20270101-180002.gz", "debug.log.2.gz").replace("debug.log-20270102-000002.gz", "debug.log.1.gz"), {"rotation-on-schedule": "UNKNOWN"})
expect("no rotated copy yet", drop_lines(BASE, lambda l: "debug.log-2027" in l), {"rotation-on-schedule": "UNKNOWN"})
o = out(BASE)
ok("copy seconds shown", "debug.log-20270101-180002.gz  name time 2027-01-01T18:00:02Z  second 2 of its minute  last write +1 s  fits L1" in o)
ok("copy seconds shown, second file", "debug.log-20270102-000002.gz  name time 2027-01-02T00:00:02Z  second 2 of its minute  last write +2 s  fits L1" in o)
ok("state entries shown", 'L1 state file /var/log/postfiatd/.state: 1 entries, modified 2027-01-02T00:00:02Z' in o)
ok("rule line", "/var/log/postfiatd/debug.log  [/etc/logrotate.d/postfiatd]  size 50M, rotate 3, copytruncate, compress" in o and "(delayed)" not in o)
ok("invocation line", "L1  by J2 (J2, schedule '0 */6 * * *')  config /etc/logrotate.d/postfiatd  state /var/log/postfiatd/.state" in o)
ok("guard wording", "guard: /usr/sbin/anacron is absent, so the rest of the line runs" in o)
ok("processes line", "postfiatd (pid 1, parent 0, started 2026-11-30T00:53:20Z), cron (pid 7, parent 1, started 2026-11-30T00:53:20Z)" in o)
ok("packages line", "packages: cron 3.0pl1-184ubuntu2, logrotate 3.21.0-2build1" in o)
ok("ignored placeholder listed with 0 job lines", "ignored by cron: /etc/cron.d/.placeholder (name has characters other than letters, digits, _ and -; 0 job line(s) inside)" in o)
# cron.d file rules
expect("cron.d file writable by group", sub(BASE, "X /etc/cron.d/node-logrotate f 0644 0", "X /etc/cron.d/node-logrotate f 0664 0"),
       {"crond-ignored-files": "WARN", "node-log-reopen": "WARN", "rotation-on-schedule": "UNKNOWN", "retention": "UNKNOWN", "state-files": "UNKNOWN"})
expect("cron.d file writable by other", sub(BASE, "X /etc/cron.d/node-logrotate f 0644 0", "X /etc/cron.d/node-logrotate f 0646 0"),
       {"crond-ignored-files": "WARN", "node-log-reopen": "WARN", "rotation-on-schedule": "UNKNOWN", "retention": "UNKNOWN", "state-files": "UNKNOWN"})
expect("cron.d file not owned by root", sub(BASE, "X /etc/cron.d/node-logrotate f 0644 0", "X /etc/cron.d/node-logrotate f 0644 5"),
       {"crond-ignored-files": "WARN", "node-log-reopen": "WARN", "rotation-on-schedule": "UNKNOWN", "retention": "UNKNOWN", "state-files": "UNKNOWN"})
# guards
t = sub(BASE, "X /usr/sbin/anacron - 0 0 0 0", "X /usr/sbin/anacron f 0755 0 9 1700000000")
expect("anacron present: daily line is left to it", t, {"dead-jobs": "WARN"})
ok("anacron present: no script listed as run", "runs /etc/cron.daily/cleanup" not in out(t))
expect("anacron present but not executable", sub(BASE, "X /usr/sbin/anacron - 0 0 0 0", "X /usr/sbin/anacron f 0644 0 9 1700000000"), {})
t = set_file(BASE, "/etc/cron.daily/cleanup", ["#!/bin/sh", "if [ -d /run/systemd/system ]; then", "    exit 0", "fi", "/usr/bin/find /tmp -delete"])
expect("script guard false: script runs", t, {})
t = sub(t, "X /run/systemd/system - 0 0 0 0", "X /run/systemd/system d 0755 0 40 1700000000")
expect("script guard true: script is a no-op", t, {"dead-jobs": "WARN"})
ok("no-op wording", "runs /etc/cron.daily/cleanup  -> exits at once: guard on /run/systemd/system" in out(t))
t = set_file(BASE, "/etc/cron.daily/cleanup", ["#!/bin/sh", "if [ ! -x /usr/bin/find ]; then", "    exit 0", "fi", "/usr/bin/find /tmp -delete"])
expect("negated guard, target present: runs", t, {})
expect("negated guard, target absent: no-op", sub(t, "X /usr/bin/find f 0755 0 200000 1700000000", "X /usr/bin/find - 0 0 0 0"), {"dead-jobs": "WARN"})
expect("an if without exit 0 is not a guard", set_file(BASE, "/etc/cron.daily/cleanup", ["#!/bin/sh", "if [ -d /tmp ]; then", "    /usr/bin/find /tmp -delete", "fi"]), {})
expect("a missing command outweighs an unprobed one", sub(drop_lines(BASE, lambda l: l.startswith("X /usr/bin/find ")), "B run-parts /usr/bin/run-parts", "B run-parts -"), {"commands-exist": "FAIL"})
expect("a job whose guard is unknown is not counted as overlapping", sub(drop_lines(BASE, lambda l: l.startswith("X /usr/sbin/anacron ")), "| 25 6 * * * root test", "| 0 6 * * * root test"), {"dead-jobs": "UNKNOWN"})
expect("an option of an earlier rule does not leak into the next", set_file(BASE, "/etc/logrotate.d/postfiatd", ["/var/log/a.log {", "copytruncate", "}"] + NOCT), {"node-log-reopen": "FAIL"})
expect("script command missing", sub(BASE, "X /usr/bin/find f 0755 0 200000 1700000000", "X /usr/bin/find - 0 0 0 0"), {"commands-exist": "FAIL"})
expect("script command not executable", sub(BASE, "X /usr/bin/find f 0755 0 200000 1700000000", "X /usr/bin/find f 0644 0 200000 1700000000"), {"commands-exist": "FAIL"})
expect("run-parts not found", sub(BASE, "B run-parts /usr/bin/run-parts", "B run-parts -"), {"commands-exist": "FAIL"})
# schedules inside the fixture
expect("two jobs share 06:00", sub(BASE, "| 25 6 * * * root test", "| 0 6 * * * root test"), {"overlap": "WARN"})
ok("overlap count", "7 minute(s) in the next 7 days start more than one job; first: 2027-01-02T06:00:00Z J1+J2" in out(sub(BASE, "| 25 6 * * * root test", "| 0 6 * * * root test")))
expect("bad field", sub(BASE, "| 25 6 * * * root test", "| 25 24 * * * root test"), {"crontab-parse": "FAIL"})
expect("too few fields", sub(BASE, "| 0 */6 * * * root /usr/sbin/logrotate -s /var/log/postfiatd/.state /etc/logrotate.d/postfiatd", "| 0 */6 * * * root"),
       {"crontab-parse": "FAIL", "node-log-reopen": "WARN", "rotation-on-schedule": "UNKNOWN", "retention": "UNKNOWN", "state-files": "UNKNOWN"})
t = sub(BASE, "D /var/spool/cron/crontabs 0\nE", "D /var/spool/cron/crontabs 1\nX /var/spool/cron/crontabs/alice f 0600 1000 30 1700000000\nE\nF /var/spool/cron/crontabs/alice 2\n| MAILTO=x\n| @reboot /usr/bin/find /tmp")
expect("user crontab with @reboot", t, {})
ok("user crontab: user from file name, no user field", "schedule '@reboot'  user alice" in out(t) and "command: /usr/bin/find /tmp" in out(t))
ok("@reboot wording", "fires: once when the cron daemon starts" in out(t))
ok("three job lines in three files", "3 job line(s) in 3 file(s), all parse" in out(t))

# ---- 4. schedules
T0 = 1798867800  # 2027-01-02T05:30:00Z, Saturday


def n(s, minutes=1440):
    return len(ca.Schedule(s).fires(T0, minutes))


def first(s, minutes=10080):
    f = ca.Schedule(s).fires(T0, minutes)
    return time.strftime("%Y-%m-%dT%H:%M", time.gmtime(f[0])) if f else None


eq("*/15", n("*/15 * * * *"), 96)
eq("0-10/5", n("0-10/5 * * * *"), 72)
eq("list and range", n("5,35 1-2 * * *"), 4)
eq("every minute", n("* * * * *"), 1440)
eq("every minute: first is the next minute", first("* * * * *"), "2027-01-02T05:31")
eq("the snapshot minute itself is not counted", first("30 5 * * *"), "2027-01-03T05:30")
eq("single value with a step is that value", n("5/15 * * * *"), 24)
eq("dow only: Monday", first("0 0 * * 1"), "2027-01-04T00:00")
eq("dow only: one in a week", n("0 0 * * 1", 10080), 1)
eq("dom only: none in the week", n("0 0 1 * *", 10080), 0)
eq("dom and dow both set: either matches", n("0 0 5 * 1", 10080), 2)
eq("dom and dow both set: first", first("0 0 5 * 1"), "2027-01-04T00:00")
eq("dom */2 counts as a star: both must match", n("0 0 */2 * 1", 10080), 0)
eq("dow star-step with a dom: both must match", n("0 0 4 * */1", 10080), 1)
eq("sunday as 0", first("0 0 * * 0"), "2027-01-03T00:00")
eq("sunday as 7", first("0 0 * * 7"), "2027-01-03T00:00")
eq("sunday by name", first("0 0 * * sun"), "2027-01-03T00:00")
eq("saturday is 6: next one a week on", first("0 12 * * 6"), "2027-01-02T12:00")
eq("month by name", ca.Schedule("0 0 1 jan *").match(time.gmtime(calendar.timegm((2028, 1, 1, 0, 0, 0)))), True)
eq("month by name, other month", ca.Schedule("0 0 1 jan *").match(time.gmtime(calendar.timegm((2028, 2, 1, 0, 0, 0)))), False)
eq("month range", ca.Schedule("0 0 1 3-5 *").match(time.gmtime(calendar.timegm((2027, 5, 1, 0, 0, 0)))), True)
eq("month range, outside", ca.Schedule("0 0 1 3-5 *").match(time.gmtime(calendar.timegm((2027, 6, 1, 0, 0, 0)))), False)
eq("hour 23 allowed", n("59 23 * * *"), 1)
eq("@hourly", n("@hourly"), 24)
eq("@daily first", first("@daily"), "2027-01-03T00:00")
eq("@weekly first", first("@weekly"), "2027-01-03T00:00")
eq("@monthly first", first("@monthly", 60000), "2027-02-01T00:00")
eq("@yearly", ca.Schedule("@yearly").match(time.gmtime(calendar.timegm((2028, 1, 1, 0, 0, 0)))), True)
eq("@reboot never fires on the clock", n("@reboot"), 0)
eq("limit stops at the first fire", ca.Schedule("*/15 * * * *").fires(T0, 1440, 1), [T0 + 900])
eq("limit of two", len(ca.Schedule("*/15 * * * *").fires(T0, 1440, 2)), 2)
ok("a monthly job still shows its next fire", "next: 2027-02-01T06:52:00Z" in out(sub(BASE, "| 25 6 * * * root test", "| 52 6 1 * * root test")))
for bad in ("60 * * * *", "* 24 * * *", "* * 0 * *", "* * 32 * *", "* * * 13 *", "* * * 0 *", "* * * * 8", "*/0 * * * *",
            "a * * * *", "* * * *", "* * * * * *", "5-1 * * * *", "@sometimes", "1- * * * *"):
    try:
        ca.Schedule(bad)
        ok("rejects '%s'" % bad, False)
    except ValueError:
        ok("rejects '%s'" % bad, True)
eq("system line", ca.split_crontab_line("1 2 3 4 5 root echo a b", True), ("1 2 3 4 5", "root", "echo a b"))
eq("user line", ca.split_crontab_line("1 2 3 4 5 echo a b", False), ("1 2 3 4 5", None, "echo a b"))
eq("system nickname", ca.split_crontab_line("@daily root echo a b", True), ("@daily", "root", "echo a b"))
eq("user nickname", ca.split_crontab_line("@daily echo a b", False), ("@daily", None, "echo a b"))
eq("env line", ca.is_crontab_env("PATH = /bin"), True)
eq("not an env line", ca.is_crontab_env("1 * * * * root X=1 cmd"), False)

# ---- 5. small parsers
eq("size M", ca.parse_size("100M"), 104857600)
eq("size k", ca.parse_size("100k"), 102400)
eq("size G", ca.parse_size("2G"), 2147483648)
eq("size bytes", ca.parse_size("5"), 5)
eq("size bad", ca.parse_size("5x"), None)
for y, mo, d, h, mi, s in ((2027, 1, 2, 0, 0, 0), (2028, 3, 1, 12, 34, 56), (2028, 2, 29, 23, 59, 59), (2100, 3, 1, 0, 0, 0), (2101, 1, 1, 0, 0, 0), (2000, 12, 31, 0, 0, 1), (1970, 1, 1, 0, 0, 0)):
    eq("timegm %d-%d-%d" % (y, mo, d), ca.timegm(y, mo, d, h, mi, s), calendar.timegm((y, mo, d, h, mi, s)))
eq("dateformat order", ca.dateformat_regex("-%Y%m%d-%H%M%S")[1], ["Y", "m", "d", "H", "M", "S"])
eq("dateformat unknown letter", ca.dateformat_regex("-%Y%j"), (None, None))
eq("dateformat epoch", ca.dateformat_regex(".%s")[1], ["s"])
eq("invocation plain", ca.find_invocations("/usr/sbin/logrotate /etc/logrotate.conf"), [("/var/lib/logrotate/status", ["/etc/logrotate.conf"], False)])
eq("invocation -s", ca.find_invocations("/usr/sbin/logrotate -s /a/b /etc/x"), [("/a/b", ["/etc/x"], False)])
eq("invocation --state=", ca.find_invocations("logrotate --state=/a/b -f /etc/x /etc/y"), [("/a/b", ["/etc/x", "/etc/y"], True)])
eq("invocation --state two words", ca.find_invocations("logrotate --state /a/b /etc/x"), [("/a/b", ["/etc/x"], False)])
eq("invocation after exec", ca.find_invocations("exec /usr/sbin/logrotate /etc/x"), [("/var/lib/logrotate/status", ["/etc/x"], False)])
eq("a word after echo is not a run", ca.find_invocations("echo /usr/sbin/logrotate /etc/logrotate.conf"), [])
eq("a test on the binary is not a run", ca.find_invocations("if [ ! -x /usr/sbin/logrotate ]"), [])
eq("two runs on one line", len(ca.find_invocations("/usr/sbin/logrotate /etc/a ; /usr/sbin/logrotate -s /s /etc/b")), 2)
eq("redirections are not configs", ca.find_invocations("/usr/sbin/logrotate /etc/a >/dev/null 2>&1"), [("/var/lib/logrotate/status", ["/etc/a"], False)])
eq("command words: chain", ca.command_words("cd / && run-parts --report /etc/cron.hourly"), ["run-parts"])
eq("command words: env prefix", ca.command_words("SERVICE_MODE=1 /sbin/e2scrub_all -A -r"), ["/sbin/e2scrub_all"])
eq("command words: test is not a command", ca.command_words("test -x /usr/sbin/anacron || { cd / && run-parts /etc/cron.daily; }"), ["run-parts"])
eq("command words: pipe", ca.command_words("/usr/bin/find /tmp | wc -l"), ["/usr/bin/find", "wc"])
eq("command words: exec", ca.command_words("exec /usr/lib/apt/apt.systemd.daily"), ["/usr/lib/apt/apt.systemd.daily"])
eq("comment stripped", ca.strip_comment("  # x"), "")
eq("code kept", ca.strip_comment("  a # x "), "a # x")
# logrotate directives
snap = ca.Snap(set_file(BASE, "/etc/logrotate.conf", ["weekly", "rotate 4", "compress", "include /etc/logrotate.d"]).replace(
    "|     size 50M", "|     monthly").replace("|     compress\n", "|     compress\n|     nocompress\n").replace("F /etc/logrotate.d/postfiatd 8", "F /etc/logrotate.d/postfiatd 9"))
rules, miss = [], []
ca.parse_logrotate(snap, "/etc/logrotate.conf", {}, rules, miss, set())
eq("one rule through include", len(rules), 1)
r0 = rules[0]["opts"] if rules else {}
eq("later frequency replaces the global one", sorted(k for k in r0 if k in ("weekly", "monthly")), ["monthly"])
eq("nocompress removes the inherited compress", "compress" in r0, False)
eq("rule value beats the global value", r0.get("rotate"), "3")
eq("nothing missing", miss, [])
rules, miss = [], []
ca.parse_logrotate(snap, "/etc/nothing.conf", {}, rules, miss, set())
eq("missing config is reported", miss, ["/etc/nothing.conf"])
eq("snapshot: file body", ca.Snap(BASE).files["/etc/cron.d/node-logrotate"], ["0 */6 * * * root /usr/sbin/logrotate -s /var/log/postfiatd/.state /etc/logrotate.d/postfiatd"])
eq("snapshot: dir entries", ca.Snap(BASE).dirs["/etc/cron.daily"], ["cleanup", "notes.txt", "old"])
eq("snapshot: probes after a listing do not join it", ca.Snap(BASE).dirs["/etc/logrotate.d"], ["postfiatd"])
eq("snapshot: a probe after the end of a listing does not join it", ca.Snap("D /a 1\nX /a/x f 0644 0 1 1\nE\nX /a/y f 0644 0 1 1\n").dirs["/a"], ["x"])
eq("snapshot: exists missing", ca.Snap(BASE).exists("/usr/sbin/anacron"), False)
eq("snapshot: exists unknown", ca.Snap(BASE).exists("/nowhere"), None)
eq("snapshot: exists -d on a file", ca.Snap(BASE).exists("/usr/bin/find", "d"), False)
eq("snapshot: exists -f on a dir", ca.Snap(BASE).exists("/tmp", "f"), False)
eq("snapshot: exists -x", ca.Snap(BASE).exists("/etc/cron.daily/old", "x"), False)
eq("snapshot: truncated file body marks lines unreadable", ca.Snap("F /etc/crontab 2\n| a").files["/etc/crontab"], ["a", None])
eq("other node log path", verdicts(BASE, node_log="/var/log/other/x.log")["node-log-reopen"], "WARN")

# ---- 6. the collector on a made-up tree (nothing outside a temporary folder is touched)
tmp = tempfile.mkdtemp(prefix="cronaudit-selftest-")
try:
    root = os.path.join(tmp, "root")
    def put(path, text, mode=0o644):
        full = root + path
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            f.write(text)
        os.chmod(full, mode)
    put("/etc/crontab", "SHELL=/bin/sh\n17 * * * * root cd / && run-parts --report /etc/cron.hourly\n")
    ADDR = ".".join(["192", "0", "2", "7"])   # made-up values, built here so that no scan of this file finds them
    KEY = "n" + "A" * 40
    put("/etc/cron.d/node", "0 * * * * root /sbin/logrotate -s /var/log/node/.st /etc/logrotate.d/node\n"
                            "5 * * * * root /usr/bin/curl --token=abc123 http://" + ADDR + "/x\n"
                            "# key " + KEY + " password: hunter2\n")
    put("/etc/cron.hourly/job", "#!/bin/sh\n/usr/bin/true\n", 0o755)
    put("/etc/cron.hourly/big", "x" * 70000, 0o755)
    put("/etc/logrotate.d/node", "/var/log/node/debug.log {\n  size 1k\n  rotate 2\n  copytruncate\n  postrotate\n    /bin/echo /not/a/log\n  endscript\n}\n")
    put("/etc/timezone", "Etc/UTC\n")
    put("/usr/sbin/logrotate", "", 0o755)
    put("/usr/bin/run-parts", "", 0o755)
    put("/usr/bin/true", "", 0o755)
    put("/var/log/node/debug.log", "line\n")
    put("/var/log/node/debug.log.1", "older\n")
    put("/var/log/node/.st", 'logrotate state -- version 2\n"/var/log/node/debug.log" 2027-1-2-0:0:0\n')
    put("/var/lib/dpkg/status", "Package: cron\nStatus: install ok installed\nVersion: 1.2\n\nPackage: logrotate\nStatus: deinstall ok config-files\nVersion: 9\n\nPackage: other\nStatus: install ok installed\nVersion: 3\n")
    os.symlink("usr/sbin", root + "/sbin")
    os.symlink("/usr/share/zoneinfo/Etc/UTC", root + "/etc/localtime")
    with open(os.path.join(tmp, "outside.txt"), "w") as f:
        f.write("0 0 * * * root OUTSIDE-THE-ROOT\n")
    os.symlink("../../../outside.txt", root + "/etc/cron.d/escape")
    os.symlink("/etc/cron.d/loop", root + "/etc/cron.d/loop")

    def tree_hash():
        h = hashlib.sha256()
        for d, ds, fs in sorted(os.walk(tmp)):
            for x in sorted(ds + fs):
                p = os.path.join(d, x)
                st = os.lstat(p)
                h.update(("%s %o %d %d\n" % (p, st.st_mode, st.st_size, st.st_mtime_ns)).encode())
        return h.hexdigest()

    before = tree_hash()
    o, e = io.StringIO(), io.StringIO()
    rc = ca.collect(["--root", root], out=o, err=e, now=T0)
    snap = o.getvalue()
    eq("collector: exit 0", rc, 0)
    eq("collector: tree untouched", tree_hash(), before)
    eq("collector: stderr is the hash of stdout", e.getvalue(), "host_sha256 %s bytes=%d\n" % (hashlib.sha256(snap.encode()).hexdigest(), len(snap.encode())))
    L = snap.split("\n")
    eq("collector: first line", L[0], "#cronaudit-snapshot v1")
    eq("collector: time line", L[1], "T 1798867800 2027-01-02T05:30:00Z")
    eq("collector: last line", L[-2], "#end")
    ok("collector: localtime link", "Z localtime /usr/share/zoneinfo/Etc/UTC" in L)
    ok("collector: timezone file", "Z timezone Etc/UTC" in L)
    ok("collector: installed package listed", "P cron 1.2" in L)
    ok("collector: removed package not listed", not any(l.startswith("P logrotate") for l in L))
    ok("collector: unwatched package not listed", not any(l.startswith("P other") for l in L))
    ok("collector: link followed inside the root", any(l.startswith("X /sbin/logrotate f 0755 ") for l in L))
    ok("collector: link out of the root is not followed", "OUTSIDE-THE-ROOT" not in snap)
    ok("collector: escape link reads as missing", "X /etc/cron.d/escape - 0 0 0 0" in L)
    ok("collector: link loop reads as missing", "X /etc/cron.d/loop - 0 0 0 0" in L)
    ok("collector: token redacted", "abc123" not in snap and "--token=<redacted>" in snap)
    ok("collector: address redacted", ADDR not in snap and "<redacted-ip>" in snap)
    ok("collector: key-like string redacted", KEY not in snap and "<redacted-key>" in snap)
    ok("collector: password redacted", "hunter2" not in snap)
    ok("collector: four redactions counted", "R 4" in L)
    ok("collector: oversize file listed but not read", any(l.startswith("X /etc/cron.hourly/big f 0755 %d 70000 " % os.getuid()) for l in L) and not any(l.startswith("F /etc/cron.hourly/big") for l in L))
    ok("collector: script content", "F /etc/cron.hourly/job 2" in L)
    ok("collector: state file from -s", "F /var/log/node/.st 2" in L)
    ok("collector: default state probed", "X /var/lib/logrotate/status - 0 0 0 0" in L)
    ok("collector: log directory listed from the rule", "D /var/log/node 3" in L)
    ok("collector: log content is never read", "older" not in snap and not any(l.startswith("F /var/log/node/debug.log") for l in L))
    ok("collector: a path inside a postrotate script is not a log", not any(l.startswith("D /not") for l in L))
    ok("collector: bare command looked up", "B run-parts /usr/bin/run-parts" in L)
    ok("collector: missing bare command", "B docker -" not in L)
    ok("collector: no process list without --pid", "C - - - -" in L)
    ok("collector: missing directory", "D /etc/cron.daily -" in L)
    if os.getuid() != 0:
        eq("collector output as it is: files not owned by root are ignored by cron",
           verdicts(snap, node_log="/var/log/node/debug.log")["crond-ignored-files"], "WARN")
    asroot = "\n".join(" ".join(f[:4] + ["0"] + f[5:]) if f[0] == "X" and len(f) == 7 else " ".join(f)
                       for f in (l.split(" ") for l in L))
    # /usr/bin/curl is not in the tree (FAIL); the oversize script was not read (UNKNOWN for what depends on it)
    v = verdicts(asroot, node_log="/var/log/node/debug.log")
    eq("collector output analyzed (owner set to root in the copy)", v, {"timezone": "OK", "cron-running": "UNKNOWN", "crontab-parse": "OK", "crond-ignored-files": "OK",
                                        "commands-exist": "FAIL", "node-impact": "UNKNOWN", "node-log-reopen": "OK", "double-coverage": "OK",
                                        "dead-jobs": "UNKNOWN", "overlap": "OK", "rotation-on-schedule": "UNKNOWN", "retention": "OK",
                                        "state-files": "OK"})
    try:
        ca.collect(["--bogus"], out=io.StringIO(), err=io.StringIO())
        ok("collector: unknown argument refused", False)
    except SystemExit:
        ok("collector: unknown argument refused", True)
    try:
        ca.collect([], out=io.StringIO(), err=io.StringIO())
        ok("collector: needs --pid or --root", False)
    except SystemExit:
        ok("collector: needs --pid or --root", True)
finally:
    if tmp and os.path.basename(tmp).startswith("cronaudit-selftest-"):
        shutil.rmtree(tmp)

print("selftest: %d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
