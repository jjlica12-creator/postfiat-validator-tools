#!/usr/bin/env python3
"""timer_watch_audit.py - who watches the watchers?

Read-only audit of the systemd timers that run a validator's monitoring jobs.
For every timer whose name starts with --prefix it reports schedule, last run,
last exit result, run and failure counts, the longest gap between runs against
the expected interval, and one verdict:

  OK                 running on schedule, last run succeeded
  STALE              last run is older than the allowed gap
  FAILING            last run failed, or the failure ratio is over the limit
  DISABLED           timer is disabled or not active, so it will never fire
  NEVER_RUN          timer is active but there is no trace of any run
  INSUFFICIENT_DATA  fewer than two runs or a too-short journal: gaps unknown

Commands used (all read-only): systemctl list-timers / list-unit-files / show,
journalctl, systemd-analyze calendar. The journal query matches only systemd's
own lifecycle records (_PID=1 plus fixed MESSAGE_IDs), and message text is not
requested, so whatever the jobs print (which could include secrets) is never read.

  python3 timer_watch_audit.py audit --prefix postfiat- --days 14 > raw.json
  python3 timer_watch_audit.py selftest
Exit: 0 = no STALE/FAILING/NEVER_RUN, 1 = at least one, 2 = audit could not run.
Python 3.8+ standard library; needs systemctl list-timers -o json (checked on systemd 255).
"""
import argparse
import calendar
import json
import re
import subprocess
import sys
import time

VERSION = "1.1.0"
M_START = "7d4958e842da4a758f6c1cdc7b36dcc5"   # "Starting X..."
M_DONE = "39f53479d3a045ac8e11786248231fbf"    # "Finished/Started X." (JOB_RESULT=done)
M_JOBFAIL = "be02cf6855d2428ba40df7e9d022f03d"  # "Failed to start X."
M_RESULT = "d9b373ed55a64feb8242e02dbe79a49c"  # "X: Failed with result '...'"
M_EXIT = "98e322203f7a4ed290d09fe03c09fe15"    # "Main process exited, status=N"
BAD = ("STALE", "FAILING", "NEVER_RUN")
UNITS = {"us": 1e-6, "ms": 1e-3, "s": 1, "min": 60, "h": 3600, "d": 86400,
         "w": 604800, "month": 2629800, "y": 31557600}
TIMER_PROPS = ("Id,Unit,UnitFileState,ActiveState,TimersCalendar,TimersMonotonic,"
               "AccuracyUSec,RandomizedDelayUSec,Persistent")
SERVICE_PROPS = "Id,Type,Result,ExecMainStatus,OnFailure"


def real_run(cmd):
    """Run one read-only command and return stdout."""
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120)
    if p.returncode != 0 and not p.stdout:
        # journalctl exits 1 when nothing matches; that is an empty result, not an error
        if cmd[0] == "journalctl" and not p.stderr.strip():
            return ""
        raise RuntimeError("%s -> exit %d: %s" % (" ".join(cmd), p.returncode, p.stderr.strip()[:200]))
    if cmd[0] == "journalctl" and "not seeing messages" in p.stderr:
        raise RuntimeError("journal access is limited for this user; run with sudo or join systemd-journal")
    return p.stdout


def span(text):
    """'1h 30min' -> 5400.0; None for empty or infinity."""
    text = (text or "").strip()
    if not text or text == "infinity":
        return None
    if text == "0":
        return 0.0
    parts = re.findall(r"([\d.]+)\s*(us|ms|month|min|s|h|d|w|y)", text)
    return sum(float(n) * UNITS[u] for n, u in parts) if parts else None


def first_line(cmd):
    """Read one line, then stop the command, so a large journal is not scanned."""
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as p:
        line = p.stdout.readline()
        p.terminate()
    return line


def props(text):
    """Parse `systemctl show`; repeated keys are kept as lists."""
    d = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            d.setdefault(k, []).append(v)
    return d


def one(d, key):
    return (d.get(key) or [""])[0]


def schedule(tp, run):
    """Return (human schedule, expected interval in s, how it was derived)."""
    mono = dict(re.findall(r"\{ (\w+)=(.*?) ;", " ".join(tp.get("TimersMonotonic", []))))
    cal = re.findall(r"OnCalendar=(.*?) ;", " ".join(tp.get("TimersCalendar", [])))
    text = "; ".join(["%s=%s" % kv for kv in sorted(mono.items())] + ["OnCalendar=" + c for c in cal])
    for key in ("OnUnitActiveUSec", "OnUnitInactiveUSec"):
        if span(mono.get(key)):
            return text, span(mono[key]), key
    if len(cal) == 1:
        out = run(["systemd-analyze", "calendar", "--iterations=13", cal[0]])
        stamps = re.findall(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) UTC", out)
        ts = sorted({calendar.timegm(time.strptime(s, "%Y-%m-%d %H:%M:%S")) for s in stamps})
        if len(ts) > 1:
            return text, max(b - a for a, b in zip(ts, ts[1:])), "systemd-analyze calendar, longest of next %d gaps" % (len(ts) - 1)
    return text, None, "unknown: use --interval"


def read_runs(service, since, run):
    """Group systemd lifecycle records into runs by invocation id."""
    cmd = ["journalctl", "--no-pager", "-q", "-o", "json", "--since=@%d" % since,
           "--output-fields=MESSAGE_ID,INVOCATION_ID,JOB_RESULT,UNIT_RESULT,EXIT_STATUS",
           "_PID=1", "UNIT=" + service] + ["MESSAGE_ID=" + m for m in (M_START, M_DONE, M_JOBFAIL, M_RESULT, M_EXIT)]
    runs = {}
    for line in run(cmd).splitlines():
        r = json.loads(line)
        t = int(r["__REALTIME_TIMESTAMP"]) / 1e6
        x = runs.setdefault(r.get("INVOCATION_ID") or "t%f" % t, {"start": None, "end": None, "ok": None, "exit": None, "result": None})
        mid = r["MESSAGE_ID"]
        if mid == M_START:
            x["start"] = t
        elif mid == M_DONE:
            x["end"] = t
            x["ok"] = x["ok"] is not False and r.get("JOB_RESULT") == "done"
        elif mid == M_EXIT:
            x["exit"] = r.get("EXIT_STATUS")
        else:
            x["end"], x["ok"] = t, False
            x["result"] = r.get("UNIT_RESULT") or x["result"]
    return sorted((x for x in runs.values() if x["start"]), key=lambda x: x["start"])


def streaks(runs):
    """(successes since the last failure, longest run of consecutive failures)."""
    ok = worst = cur = 0
    for r in runs:
        ok = ok + 1 if r["ok"] else 0
        cur = cur + 1 if r["ok"] is False else 0
        worst = max(worst, cur)
    return ok, worst


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t)) if t else None


def audit_timer(name, a, now, coverage, last_trigger, run):
    tp = props(run(["systemctl", "show", name, "-p", TIMER_PROPS]))
    service = one(tp, "Unit") or name[:-6] + ".service"
    sp = props(run(["systemctl", "show", service, "-p", SERVICE_PROPS]))
    text, expected, source = schedule(tp, run)
    if name in a.interval:
        expected, source = float(a.interval[name]), "--interval"
    slack = (span(one(tp, "AccuracyUSec")) or 0) + (span(one(tp, "RandomizedDelayUSec")) or 0)
    allowed = expected + slack + max(a.grace, a.grace_ratio * expected) if expected else None
    runs = read_runs(service, now - a.days * 86400, run)
    starts = [r["start"] for r in runs]
    gaps = sorted(((b - x, x, b) for x, b in zip(starts, starts[1:])), reverse=True)
    failed = [r for r in runs if r["ok"] is False]
    last = max([t for t in (last_trigger, starts[-1] if starts else None) if t], default=None)
    age = now - last if last else None
    over = [g for g in gaps if allowed and g[0] > allowed]
    result = one(sp, "Result")
    reasons, notes = [], []
    last_failed = bool(runs and runs[-1]["ok"] is False) or result not in ("", "success")
    ratio = len(failed) / len(runs) if runs else 0.0
    ok_streak, fail_streak = streaks(runs)

    if one(tp, "UnitFileState") == "disabled" or one(tp, "ActiveState") != "active":
        verdict = "DISABLED"
        reasons.append("UnitFileState=%s ActiveState=%s" % (one(tp, "UnitFileState"), one(tp, "ActiveState")))
    elif last is None:
        verdict = "NEVER_RUN"
        reasons.append("no LastTrigger and no start record in the window")
    elif allowed and age > allowed:
        verdict = "STALE"
        reasons.append("last run %.0f s ago, allowed %.0f s" % (age, allowed))
    elif last_failed or (len(failed) >= 2 and ratio >= a.fail_ratio):
        verdict = "FAILING"
        reasons.append("last run failed" if last_failed else "%d of %d runs failed" % (len(failed), len(runs)))
    elif expected is None or len(runs) < 2 or coverage < 2 * expected:
        verdict = "INSUFFICIENT_DATA"
        reasons.append("%d run(s) in %.1f d of journal, interval %s s" % (len(runs), coverage / 86400, expected))
    else:
        verdict = "OK"
        reasons.append("last run %.0f s ago, allowed %.0f s" % (age, allowed))
    if failed and verdict != "FAILING":
        notes.append("%d failed run(s) in the window, later runs succeeded" % len(failed))
    if verdict == "FAILING" and not last_failed:
        notes.append("the last %d run(s) succeeded: FAILING describes the whole window, use a shorter --days for the current state" % ok_streak)
    if over:
        notes.append("%d gap(s) longer than allowed in the window" % len(over))
    if verdict != "DISABLED" and not one(sp, "OnFailure"):
        notes.append("service has no OnFailure=: systemd itself tells nobody when this job fails")
    if verdict == "DISABLED" and name in a.expect_disabled:
        notes.append("declared intentional with --expect-disabled")
    return {
        "timer": name, "service": service, "verdict": verdict, "reasons": reasons, "notes": notes,
        "enabled": one(tp, "UnitFileState"), "active": one(tp, "ActiveState"),
        "schedule": text, "expected_interval_s": expected, "interval_source": source,
        "allowed_gap_s": round(allowed, 1) if allowed else None, "persistent": one(tp, "Persistent"),
        "last_trigger": iso(last_trigger), "last_start_journal": iso(starts[-1]) if starts else None,
        "last_run_age_s": round(age) if age is not None else None,
        "last_result": result, "last_exit_status": one(sp, "ExecMainStatus"),
        "runs": len(runs), "succeeded": sum(r["ok"] is True for r in runs), "failed": len(failed),
        "unfinished": sum(r["ok"] is None for r in runs), "failure_ratio": round(ratio, 5),
        "ok_streak": ok_streak, "longest_failure_streak": fail_streak,
        "failures": [{"start": iso(r["start"]), "exit": r["exit"], "result": r["result"]} for r in failed[-20:]],
        "first_run_in_window": iso(starts[0]) if starts else None,
        "longest_gap_s": round(gaps[0][0], 1) if gaps else None,
        "longest_gap_from": iso(gaps[0][1]) if gaps else None,
        "longest_gap_to": iso(gaps[0][2]) if gaps else None,
        "median_gap_s": round(gaps[len(gaps) // 2][0], 1) if gaps else None,
        "gaps_over_allowed": len(over),
        "on_failure": one(sp, "OnFailure") or None,
    }


def journal_start(since, first):
    """First journal record at or after `since`: how far back the evidence reaches."""
    line = first(["journalctl", "--no-pager", "-q", "-o", "json", "--since=@%d" % since, "--output-fields=MESSAGE_ID", "_PID=1"])
    return int(json.loads(line)["__REALTIME_TIMESTAMP"]) / 1e6 if line.strip() else None


def audit(a, now=None, run=real_run, first_rec=first_line):
    now = now or time.time()
    pattern = a.prefix + "*.timer"
    listed = {t["unit"]: (t.get("last") or 0) / 1e6 or None for t in json.loads(run(["systemctl", "list-timers", "--all", "-o", "json", pattern]) or "[]")}
    files = {l.split()[0] for l in run(["systemctl", "list-unit-files", "--no-legend", "--no-pager", pattern]).splitlines() if l.split()}
    names = sorted(set(listed) | files)
    first = journal_start(now - a.days * 86400, first_rec)
    coverage = now - first if first else 0
    timers = [audit_timer(n, a, now, coverage, listed.get(n), run) for n in names]
    counts = {}
    for t in timers:
        counts[t["verdict"]] = counts.get(t["verdict"], 0) + 1
    return {
        "tool": "timer_watch_audit.py", "tool_version": VERSION, "generated_at": iso(now),
        "parameters": {"prefix": a.prefix, "days": a.days, "grace_s": a.grace, "grace_ratio": a.grace_ratio,
                       "fail_ratio": a.fail_ratio, "interval": a.interval, "expect_disabled": a.expect_disabled},
        "window_start": iso(now - a.days * 86400), "journal_first_record": iso(first),
        "journal_coverage_days": round(coverage / 86400, 3),
        "timers_found": len(names), "missing_from_list_timers": sorted(files - set(listed)),
        "verdict_counts": counts, "timers": timers,
    }


# ---- self-test: canned command output goes through the same parsers as a real run ----

def fake_host(now, jobs):
    """Return a run() stand-in. jobs: name -> dict(every, starts, fails, enabled, active, cal, result)."""
    def rec(svc, i, t, mid, **kw):
        return json.dumps(dict({"__REALTIME_TIMESTAMP": str(int(t * 1e6)), "MESSAGE_ID": mid, "INVOCATION_ID": "%s%d" % (svc, i)}, **kw))

    def run(cmd):
        line = " ".join(cmd)
        if cmd[1] == "list-timers":
            return json.dumps([{"unit": n, "last": int(j["starts"][-1] * 1e6) if j["starts"] else 0} for n, j in jobs.items() if j.get("active", "active") == "active"])
        if cmd[1] == "list-unit-files":
            return "\n".join("%s %s enabled" % (n, j.get("enabled", "enabled")) for n, j in jobs.items())
        if cmd[0] == "systemd-analyze":
            return "\n".join("  Iteration: %s UTC" % time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(now + i * 86400)) for i in range(5))
        if cmd[0] == "systemctl" and ".timer" in line:
            n = next(x for x in cmd if x.endswith(".timer"))
            j = jobs[n]
            sched = ("TimersCalendar={ OnCalendar=*-*-* 16:30:00 ; next_elapse=Sat 2026-12-12 16:30:00 UTC }" if j.get("cal")
                     else "TimersMonotonic={ OnUnitActiveUSec=%s ; next_elapse=1min }" % j["every"])
            return "\n".join(["Id=" + n, "Unit=" + n[:-6] + ".service", sched, "AccuracyUSec=1min", "RandomizedDelayUSec=0",
                              "Persistent=yes",
                              "UnitFileState=" + j.get("enabled", "enabled"), "ActiveState=" + j.get("active", "active")])
        if cmd[0] == "systemctl":
            n = next(x for x in cmd if x.endswith(".service"))[:-8] + ".timer"
            return "Result=%s\nExecMainStatus=%d\nOnFailure=" % (jobs[n].get("result", "success"), 0 if jobs[n].get("result", "success") == "success" else 1)
        if cmd[0] == "journalctl" and "UNIT=" not in line:
            return rec("boot", 0, now - 14 * 86400 + 1, "x")
        svc = next(x for x in cmd if x.startswith("UNIT="))[5:]
        j, out = jobs[svc[:-8] + ".timer"], []
        for i, t in enumerate(j["starts"]):
            out.append(rec(svc, i, t, M_START))
            if i in j.get("fails", ()):
                out += [rec(svc, i, t + 1, M_EXIT, EXIT_STATUS="1"), rec(svc, i, t + 1, M_RESULT, UNIT_RESULT="exit-code"),
                        rec(svc, i, t + 1, M_JOBFAIL, JOB_RESULT="failed")]
            else:
                out.append(rec(svc, i, t + 1, M_DONE, JOB_RESULT="done"))
        return "\n".join(out)
    return run


def fake(now, jobs):
    run = fake_host(now, jobs)
    return run, run


def selftest():
    now = 1800000000
    every5 = [now - 100 - 300 * i for i in range(200)][::-1]
    daily = [now - 3600 - 86400 * i for i in range(10)][::-1]
    jobs = {
        "t-healthy.timer": dict(every="5min", starts=every5),
        "t-healthy-daily.timer": dict(cal=True, starts=daily),
        "t-stale.timer": dict(every="5min", starts=[t - 7200 for t in every5]),
        "t-failing-last.timer": dict(every="5min", starts=every5, fails={199}, result="exit-code"),
        "t-failing-often.timer": dict(every="5min", starts=every5, fails=set(range(0, 198, 10))),
        "t-recovered.timer": dict(every="5min", starts=every5, fails={50}),
        "t-hole.timer": dict(every="5min", starts=[t for t in every5 if not now - 20000 < t < now - 13000]),
        "t-disabled.timer": dict(every="5min", starts=[], enabled="disabled", active="inactive"),
        "t-stopped.timer": dict(every="5min", starts=every5, active="inactive"),
        "t-never.timer": dict(every="5min", starts=[]),
        "t-once.timer": dict(cal=True, starts=[now - 3600]),
    }
    r = audit(parse(["audit", "--prefix", "t-"]), now, *fake(now, jobs))
    got = {t["timer"]: t for t in r["timers"]}
    checks = [("verdict " + n, got[n]["verdict"], v) for n, v in [
        ("t-healthy.timer", "OK"), ("t-healthy-daily.timer", "OK"), ("t-stale.timer", "STALE"),
        ("t-failing-last.timer", "FAILING"), ("t-failing-often.timer", "FAILING"), ("t-recovered.timer", "OK"),
        ("t-hole.timer", "OK"), ("t-disabled.timer", "DISABLED"), ("t-stopped.timer", "DISABLED"),
        ("t-never.timer", "NEVER_RUN"), ("t-once.timer", "INSUFFICIENT_DATA")]]
    checks += [
        ("healthy run count", got["t-healthy.timer"]["runs"], 200),
        ("healthy longest gap", got["t-healthy.timer"]["longest_gap_s"], 300.0),
        ("allowed gap = 300 + 60 accuracy + 75 grace", got["t-healthy.timer"]["allowed_gap_s"], 435.0),
        ("daily interval from calendar", got["t-healthy-daily.timer"]["expected_interval_s"], 86400.0),
        ("recovered failure still counted", got["t-recovered.timer"]["failed"], 1),
        ("recovered failure exit status", got["t-recovered.timer"]["failures"][0]["exit"], "1"),
        ("old hole is reported though verdict is OK", got["t-hole.timer"]["gaps_over_allowed"], 1),
        ("failing-often count", got["t-failing-often.timer"]["failed"], 20),
        ("failing-last ok streak", got["t-failing-last.timer"]["ok_streak"], 0),
        ("failing-often ok streak", got["t-failing-often.timer"]["ok_streak"], 9),
        ("failing-often longest failure streak", got["t-failing-often.timer"]["longest_failure_streak"], 1),
        ("disabled timers missing from list-timers", r["missing_from_list_timers"], ["t-disabled.timer", "t-stopped.timer"]),
        ("exit code with problems", exit_code(r), 1),
        ("exit code healthy only", exit_code(audit(parse(["audit", "--prefix", "t-"]), now,
                                                    *fake(now, {"t-healthy.timer": jobs["t-healthy.timer"]}))), 0),
        ("span 1w 1d 2h 3min 4.5s", span("1w 1d 2h 3min 4.5s"), 698584.5),
    ]
    bad = 0
    for name, g, want in checks:
        bad += g != want
        print("%-4s %-46s got=%s%s" % ("PASS" if g == want else "FAIL", name, g, "" if g == want else " want=%s" % (want,)))
    print("selftest: %d checks, %d failed" % (len(checks), bad))
    return 1 if bad else 0


def exit_code(r):
    return 1 if any(t["verdict"] in BAD for t in r["timers"]) else 0


def pair(text):
    k, v = text.split("=", 1)
    return k, float(v)


def parse(argv):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("selftest", help="run the synthetic checks (no systemd needed)")
    q = sub.add_parser("audit", help="audit this host, JSON on stdout")
    q.add_argument("--prefix", required=True, help="timer name prefix, e.g. postfiat-")
    q.add_argument("--days", type=float, default=14, help="lookback window (default 14)")
    q.add_argument("--interval", type=pair, action="append", default=[], metavar="TIMER=SECONDS", help="override the expected interval")
    q.add_argument("--grace", type=float, default=60, help="minimum extra seconds allowed (default 60)")
    q.add_argument("--grace-ratio", type=float, default=0.25, help="extra allowed as a share of the interval (default 0.25)")
    q.add_argument("--fail-ratio", type=float, default=0.05, help="FAILING at this failure share, with 2+ failures (default 0.05)")
    q.add_argument("--expect-disabled", action="append", default=[], metavar="TIMER", help="note that this timer is off on purpose")
    a = p.parse_args(argv)
    if a.cmd == "audit":
        a.interval = dict(a.interval)
    return a


def main():
    a = parse(sys.argv[1:])
    if a.cmd == "selftest":
        return selftest()
    try:
        r = audit(a)
    except (RuntimeError, OSError, subprocess.TimeoutExpired, ValueError) as e:
        print("audit could not run: %s" % e, file=sys.stderr)
        return 2
    if not r["timers"]:
        print("audit could not run: no timers match prefix %r" % a.prefix, file=sys.stderr)
        return 2
    json.dump(r, sys.stdout, indent=1)
    print()
    return exit_code(r)


if __name__ == "__main__":
    sys.exit(main())
