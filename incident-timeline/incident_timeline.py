#!/usr/bin/env python3
"""incident_timeline.py - read-only incident timeline builder for a validator host.

Two commands:

  collect   Read the systemd journal for a UTC window (journalctl -o json), the
            boot list and the container's current state (docker inspect), and
            save a small redacted snapshot folder. Nothing on the host is
            changed; the only writes are the snapshot files.
  build     Offline. Turn a snapshot folder into one ordered timeline with
            classified events, measured gaps, "host down" and "container not
            running" durations. Anything the snapshot cannot prove is UNKNOWN.

Python 3 standard library only.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys

VERSION = "1.0.0"
STEP_MIN_S = 0.1          # realtime-vs-monotonic jump that counts as a clock step
CONSISTENT_S = 5.0        # docker StartedAt vs journal container start tolerance
TEXT_MAX = 110

# kind, identifier regex (SYSLOG_IDENTIFIER / _COMM), message regex.
# {CID} is replaced by the container id (or a 64-hex wildcard when unknown).
RULES = [
    ("shutdown_requested", r"^systemd-logind$",
     r"^(The system will (reboot|power off|halt) now!|System is (rebooting|powering down|halting))"),
    ("shutdown_requested", r"^sudo$",
     r"COMMAND=\S*(systemctl (reboot|poweroff|halt)|/shutdown\b|/reboot\b|/poweroff\b)"),
    ("container_cmd", r"^sudo$",
     r"COMMAND=\S*docker (stop|restart|kill|start|rm|compose)\b"),
    ("docker_stopping", r"^systemd$", r"^Stopping docker\.service\b"),
    ("docker_stopped", r"^systemd$", r"^Stopped docker\.service\b"),
    ("docker_starting", r"^systemd$", r"^Starting docker\.service\b"),
    ("docker_started", r"^systemd$", r"^Started docker\.service\b"),
    ("container_stopped", r"^systemd$", r"^docker-{CID}\.scope: Deactivated successfully"),
    ("container_started", r"^systemd$", r"^Started docker-{CID}\.scope\b"),
    ("oom_kill", r"^kernel$", r"(Out of memory: Killed process|oom-kill:|Memory cgroup out of memory)"),
    ("journal_stopped", r"^systemd-journald$", r"^Journal stopped"),
    ("kernel_boot", r"^kernel$", r"^Linux version "),
    ("journal_started", r"^systemd-journald$", r"^Journal started"),
    ("network_online", r"^systemd$", r"^Reached target network-online\.target\b"),
    ("time_source_selected", r"^chronyd$", r"^Selected source "),
    ("clock_step_logged", r"^chronyd$", r"^System clock was stepped by "),
    ("time_source_selected", r"^systemd-timesyncd$", r"^(Initial clock synchronization|Contacted time server)"),
    ("boot_finished", r"^systemd$", r"^Startup finished in .*\(kernel\)"),
]
DEFAULT_MONITOR = r"(healthcheck|autoheal|monitor|watchdog)"
STATUS_ORDER = ["shutdown_requested", "docker_stopping", "container_stopped",
                "docker_stopped", "journal_stopped", "kernel_boot", "network_online",
                "docker_starting", "container_started", "docker_started",
                "time_source_selected", "boot_finished", "monitor_check"]

IP4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
IP6 = re.compile(r"(?<![0-9A-Fa-f:])(?:[0-9A-Fa-f]{1,4}:){3,7}[0-9A-Fa-f]{1,4}(?![0-9A-Fa-f:])")
MAC = re.compile(r"(?<![0-9A-Fa-f:])(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}(?![0-9A-Fa-f:])")
FPR = re.compile(r"SHA256:[A-Za-z0-9+/]{20,}")
HEX64 = re.compile(r"\b[0-9a-f]{64}\b")     # container ids: keep the 12-character short form
B58 = re.compile(r"\b[np][1-9A-HJ-NP-Za-km-z]{40,}\b")


def redact(text, hostname=""):
    """Replace addresses, key fingerprints, base58 keys and the hostname."""
    text = MAC.sub("<mac>", text)
    text = IP4.sub("<ip>", text)
    text = IP6.sub("<ip6>", text)
    text = FPR.sub("<fingerprint>", text)
    text = B58.sub("<key>", text)
    text = HEX64.sub(lambda m: m.group(0)[:12], text)
    if hostname:
        text = text.replace(hostname, "<host>")
    return text


def compile_rules(container_id, monitor_regex):
    cid = re.escape(container_id) if container_id else r"[0-9a-f]{64}"
    out = [(k, re.compile(i), re.compile(m.replace("{CID}", cid))) for k, i, m in RULES]
    out.append(("monitor_check", re.compile(monitor_regex), re.compile(r".")))
    return out


def classify(ident, msg, rules):
    """Return the event kind for one journal line, or None."""
    for kind, ire, mre in rules:
        if ire.search(ident) and mre.search(msg):
            if kind == "monitor_check" and ident in ("systemd", "sudo", "kernel"):
                continue
            return kind
    return None


def iso(us):
    if us is None:
        return None
    t = dt.datetime.fromtimestamp(us / 1e6, dt.timezone.utc)
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + "%06dZ" % t.microsecond


def parse_iso(s):
    """Docker time (nanoseconds, Z) -> microseconds since the epoch, or None."""
    m = re.match(r"^(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(?:\.(\d+))?Z$", s or "")
    if not m:
        return None
    y, mo, d, h, mi, se = (int(x) for x in m.groups()[:6])
    if y < 1970:
        return None
    frac = (m.group(7) or "0")[:6].ljust(6, "0")
    base = dt.datetime(y, mo, d, h, mi, se, tzinfo=dt.timezone.utc)
    return int(base.timestamp()) * 1000000 + int(frac)


def msg_text(v):
    if isinstance(v, str):
        return v
    if isinstance(v, list):          # journald gives a byte list for non-UTF-8 text
        try:
            return bytes(v).decode("utf-8", "replace")
        except (ValueError, TypeError):
            return ""
    return ""


def run(cmd, timeout=120):
    """Run a command (list). Return (exit code, stdout text, stderr text)."""
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout)
        return p.returncode, p.stdout.decode("utf-8", "replace"), p.stderr.decode("utf-8", "replace")
    except FileNotFoundError as e:
        return 127, "", str(e)
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"


# ---------------------------------------------------------------- collect

def filter_journal(lines, rules, hostname_hint=""):
    """Reduce raw `journalctl -o json` lines to kept events and per-boot facts."""
    events, boots, order, bad = [], {}, [], 0
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
            rt = int(e["__REALTIME_TIMESTAMP"])
            boot = e["_BOOT_ID"]
        except (ValueError, KeyError, TypeError):
            bad += 1
            continue
        try:
            mono = int(e.get("__MONOTONIC_TIMESTAMP"))
        except (ValueError, TypeError):
            mono = None
        host = e.get("_HOSTNAME") if isinstance(e.get("_HOSTNAME"), str) else hostname_hint
        ident = e.get("SYSLOG_IDENTIFIER") or e.get("_COMM") or ""
        if not isinstance(ident, str):
            ident = ""
        msg = msg_text(e.get("MESSAGE"))
        b = boots.get(boot)
        if b is None:
            b = boots[boot] = {"boot_id": boot, "entries": 0, "first_us": rt, "last_us": rt,
                               "first_mono_us": mono, "last_mono_us": mono,
                               "clock_steps": [], "_prev": None}
            order.append(boot)
        b["entries"] += 1
        b["first_us"] = min(b["first_us"], rt)
        if rt >= b["last_us"]:
            b["last_us"], b["last_mono_us"] = rt, mono
        if mono is not None:
            off = rt - mono
            if b["_prev"] is not None:
                delta = (off - b["_prev"][0]) / 1e6
                if abs(delta) >= STEP_MIN_S:
                    b["clock_steps"].append({"before_us": b["_prev"][1], "after_us": rt,
                                             "step_s": round(delta, 6)})
            b["_prev"] = (off, rt)
        kind = classify(ident, msg, rules)
        if kind:
            events.append({"t_us": rt, "mono_us": mono, "boot_id": boot, "ident": ident,
                           "kind": kind, "msg": redact(msg, host)[:400]})
    for b in boots.values():
        del b["_prev"]
    return events, [boots[k] for k in order], bad


def cmd_collect(a):
    os.makedirs(a.out, exist_ok=True)
    docker = shlex.split(a.docker_cmd)
    jctl = shlex.split(a.journalctl_cmd)
    meta = {"tool": "incident_timeline", "version": VERSION, "since": a.since, "until": a.until,
            "container": a.container, "monitor_regex": a.monitor_regex,
            "collected_at": iso(int(dt.datetime.now(dt.timezone.utc).timestamp() * 1e6)),
            "commands": []}

    fmt = "{{.Id}}|{{.State.Status}}|{{.State.StartedAt}}|{{.State.FinishedAt}}|{{.RestartCount}}|{{.State.OOMKilled}}|{{.State.ExitCode}}"
    rc, out, err = run(docker + ["inspect", "--format", fmt, a.container])
    meta["commands"].append({"cmd": a.docker_cmd + " inspect --format <fields> " + a.container, "exit": rc})
    cid = ""
    parts = out.strip().split("|")
    if rc == 0 and len(parts) == 7 and re.fullmatch(r"[0-9a-f]{64}", parts[0]):
        cid = parts[0]
        state = {"available": True, "id": cid[:12], "status": parts[1], "started_at": parts[2],
                 "finished_at": parts[3], "restart_count": parts[4], "oom_killed": parts[5],
                 "exit_code": parts[6]}
    else:
        state = {"available": False, "error": (err.strip() or "unexpected output")[:200]}
    with open(os.path.join(a.out, "container.json"), "w") as f:
        json.dump(state, f, indent=1, sort_keys=True)
        f.write("\n")

    rules = compile_rules(cid, a.monitor_regex)
    cmd = jctl + ["--no-pager", "-q", "--utc", "-o", "json", "--since", a.since, "--until", a.until]
    rc, out, err = run(cmd, timeout=300)
    meta["commands"].append({"cmd": " ".join(shlex.quote(c) for c in cmd), "exit": rc})
    jpath = os.path.join(a.out, "journal.jsonl")
    if rc == 0:
        events, boots, bad = filter_journal(out.splitlines(), rules)
        with open(jpath, "w") as f:
            for e in events:
                f.write(json.dumps(e, sort_keys=True) + "\n")
        with open(os.path.join(a.out, "boots.json"), "w") as f:
            json.dump({"boots": boots, "unparsed_lines": bad}, f, indent=1, sort_keys=True)
            f.write("\n")
        meta["journal"] = {"entries_read": sum(b["entries"] for b in boots), "events_kept": len(events),
                           "unparsed_lines": bad}
    else:
        meta["journal"] = {"error": (err.strip() or "journalctl failed")[:200]}
        for name in ("journal.jsonl", "boots.json"):
            p = os.path.join(a.out, name)
            if os.path.exists(p):
                os.remove(p)
    with open(os.path.join(a.out, "meta.json"), "w") as f:
        json.dump(meta, f, indent=1, sort_keys=True)
        f.write("\n")
    print("collect: wrote %s (%s)" % (a.out, json.dumps(meta["journal"], sort_keys=True)))
    return 0 if rc == 0 else 2


# ------------------------------------------------------------------ build

def load_snapshot(d):
    snap = {"events": None, "boots": None, "container": None, "meta": {}, "problems": []}
    try:
        with open(os.path.join(d, "journal.jsonl")) as f:
            ev = []
            for n, line in enumerate(f, 1):
                if not line.strip():
                    continue
                e = json.loads(line)
                if not isinstance(e.get("t_us"), int) or "kind" not in e or "boot_id" not in e:
                    raise ValueError("line %d lacks t_us/kind/boot_id" % n)
                ev.append(e)
            snap["events"] = ev
    except (OSError, ValueError) as e:
        snap["problems"].append("journal.jsonl: %s" % str(e)[:120])
    try:
        with open(os.path.join(d, "boots.json")) as f:
            snap["boots"] = json.load(f)["boots"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        snap["problems"].append("boots.json: %s" % str(e)[:120])
    try:
        with open(os.path.join(d, "container.json")) as f:
            c = json.load(f)
        snap["container"] = c if c.get("available") else None
        if not c.get("available"):
            snap["problems"].append("container.json: docker inspect not available")
    except (OSError, ValueError, AttributeError) as e:
        snap["problems"].append("container.json: %s" % str(e)[:120])
    try:
        with open(os.path.join(d, "meta.json")) as f:
            snap["meta"] = json.load(f)
    except (OSError, ValueError):
        snap["problems"].append("meta.json: missing or unreadable")
    return snap


def first(events, kind, boot=None, after=None):
    for e in events:
        if e["kind"] == kind and (boot is None or e["boot_id"] == boot) \
                and (after is None or e["t_us"] >= after):
            return e
    return None


def last(events, kind, boot=None, before=None):
    for e in reversed(events):
        if e["kind"] == kind and (boot is None or e["boot_id"] == boot) \
                and (before is None or e["t_us"] <= before):
            return e
    return None


def dur(a_us, b_us):
    if a_us is None or b_us is None:
        return None
    return round((b_us - a_us) / 1e6, 3)


def unk(reason):
    return {"value_s": None, "status": "UNKNOWN", "reason": reason}


def meas(value, basis, status="MEASURED", **extra):
    d = {"value_s": value, "status": status, "basis": basis}
    d.update(extra)
    return d


def boot_correction(boot):
    """Seconds to add to wall-clock times logged before the boot's clock steps."""
    return round(sum(s["step_s"] for s in boot.get("clock_steps", [])), 6)


def analyse_transition(old, new, events):
    """One host reboot: metrics for the change from boot `old` to boot `new`."""
    ob, nb = old["boot_id"], new["boot_id"]
    m = {}
    req = first(events, "shutdown_requested", ob)
    jstop = last(events, "journal_stopped", ob)
    kboot = first(events, "kernel_boot", nb)
    cstop = last(events, "container_stopped", ob)
    cstart = first(events, "container_started", nb)
    oom = last(events, "oom_kill", ob)
    corr = boot_correction(new)
    steps = new.get("clock_steps", [])

    def fix(us):
        """New-boot wall time corrected for clock steps that came after it."""
        if us is None:
            return None
        add = sum(s["step_s"] for s in steps if s["after_us"] > us)
        return us + int(round(add * 1e6))

    if req:
        kind = "clean_reboot"
    elif jstop:
        kind = "reboot_without_request_line"
    else:
        kind = "crash_reboot"
    m["classification"] = kind
    m["oom_kill_seen_before"] = bool(oom)

    start_us = kboot["t_us"] if kboot else None
    start_basis = "kernel 'Linux version' line"
    if start_us is None:
        start_us, start_basis = new["first_us"], "first journal entry of the new boot"
    end_old, old_basis, status = (jstop["t_us"], "'Journal stopped' line", "MEASURED") if jstop else \
        (old["last_us"], "last journal entry of the old boot (no clean stop line: upper bound)", "UPPER_BOUND")
    m["host_down"] = meas(dur(end_old, start_us), "%s -> %s" % (old_basis, start_basis), status,
                          from_utc=iso(end_old), to_utc=iso(start_us))
    if corr:
        m["host_down"]["clock_corrected_s"] = dur(end_old, fix(start_us))
        m["host_down"]["note"] = ("new boot's clock was stepped by %+.6f s after these lines; "
                                  "corrected value adds the step" % corr)

    if cstart is None:
        m["container_not_running"] = unk("no container start line in the new boot")
    else:
        if cstop:
            a_us, basis, status = cstop["t_us"], "container scope 'Deactivated' line", "MEASURED"
        else:
            a_us, basis, status = old["last_us"], \
                "last journal entry of the old boot (no container stop line: upper bound)", "UPPER_BOUND"
        m["container_not_running"] = meas(dur(a_us, cstart["t_us"]),
                                          "%s -> container scope 'Started' line" % basis, status,
                                          from_utc=iso(a_us), to_utc=iso(cstart["t_us"]))
        if corr:
            fixed = dur(a_us, fix(cstart["t_us"]))
            if fixed != m["container_not_running"]["value_s"]:
                m["container_not_running"]["clock_corrected_s"] = fixed

    if req and jstop:
        m["shutdown_duration"] = meas(dur(req["t_us"], jstop["t_us"]),
                                      "first shutdown request -> 'Journal stopped'")
    else:
        m["shutdown_duration"] = unk("needs a shutdown request line and a 'Journal stopped' line")
    if req and cstop:
        m["request_to_container_stop"] = meas(dur(req["t_us"], cstop["t_us"]),
                                              "first shutdown request -> container scope 'Deactivated'")
    else:
        m["request_to_container_stop"] = unk("needs a shutdown request line and a container stop line")

    def mono_gap(a, b, label):
        if a is None or b is None:
            return unk("needs both lines: %s" % label)
        if a.get("mono_us") is not None and b.get("mono_us") is not None:
            return meas(dur(a["mono_us"], b["mono_us"]), label + " (monotonic clock)")
        return meas(dur(a["t_us"], b["t_us"]), label + " (wall clock)")

    m["boot_to_container_start"] = mono_gap(kboot, cstart, "kernel boot -> container start")
    net = first(events, "network_online", nb)
    m["boot_to_network_online"] = mono_gap(kboot, net, "kernel boot -> network-online target")
    mon = first(events, "monitor_check", nb, after=cstart["t_us"]) if cstart else None
    m["container_start_to_first_monitor_check"] = mono_gap(cstart, mon,
                                                           "container start -> first monitoring line")
    if mon:
        m["first_monitor_check_text"] = mon["msg"][:TEXT_MAX]
    m["clock_step_total_s"] = corr
    m["clock_steps"] = [{"after_utc": iso(s["after_us"]), "step_s": s["step_s"]} for s in steps]
    m["old_boot"], m["new_boot"] = ob[:8], nb[:8]
    return m


def analyse_container_restarts(boots, events):
    """Container stop/start pairs inside one boot (no host reboot)."""
    out = []
    for b in boots:
        bid = b["boot_id"]
        evs = [e for e in events if e["boot_id"] == bid and e["kind"] in ("container_stopped", "container_started")]
        stop = None
        for e in evs:
            if e["kind"] == "container_stopped":
                stop = e
            elif stop is not None:
                d = meas(dur(stop["mono_us"], e["mono_us"]) if stop.get("mono_us") is not None
                         and e.get("mono_us") is not None else dur(stop["t_us"], e["t_us"]),
                         "container scope 'Deactivated' -> 'Started' in the same boot",
                         from_utc=iso(stop["t_us"]), to_utc=iso(e["t_us"]))
                cmd = last([x for x in events if x["boot_id"] == bid], "container_cmd", before=stop["t_us"])
                oom = last([x for x in events if x["boot_id"] == bid], "oom_kill", before=stop["t_us"])
                out.append({"boot": bid[:8], "container_not_running": d,
                            "operator_command_before": cmd["msg"][:TEXT_MAX] if cmd else None,
                            "oom_kill_seen_before": bool(oom)})
                stop = None
        if stop is not None:
            later_boot = any(x["first_us"] > b["first_us"] for x in boots)
            if not later_boot:
                out.append({"boot": bid[:8], "container_not_running":
                            unk("container stopped at %s and no start line follows in the window" % iso(stop["t_us"])),
                            "operator_command_before": None, "oom_kill_seen_before": False})
    return out


def build(snap):
    res = {"tool": "incident_timeline", "version": VERSION, "window": {
        "since": snap["meta"].get("since"), "until": snap["meta"].get("until")},
        "problems": list(snap["problems"])}
    if snap["events"] is None or snap["boots"] is None:
        res.update({"classification": "UNKNOWN", "timeline": [], "reboots": [], "container_restarts": [],
                    "summary": {"host_down_total": unk("journal snapshot missing"),
                                "container_not_running_total": unk("journal snapshot missing")},
                    "container_now": unk("journal snapshot missing")})
        return res
    events = sorted(snap["events"], key=lambda e: (e["t_us"], STATUS_ORDER.index(e["kind"])
                                                    if e["kind"] in STATUS_ORDER else 99))
    boots = sorted(snap["boots"], key=lambda b: b["first_us"])
    reboots = [analyse_transition(boots[i], boots[i + 1], events) for i in range(len(boots) - 1)]
    restarts = analyse_container_restarts(boots, events)

    if reboots:
        kinds = sorted(set(r["classification"] for r in reboots))
        cls = kinds[0] if len(kinds) == 1 else "mixed:" + "+".join(kinds)
    elif any(r["container_not_running"]["value_s"] is not None for r in restarts):
        cls = "container_restart"
    elif restarts:
        cls = "container_stopped"
    elif not boots:
        cls = "UNKNOWN"
        res["problems"].append("no journal entries in the window")
    else:
        cls = "no_incident"
    res["classification"] = cls

    def total(items, key):
        vals = [i[key] for i in items]
        if not vals:
            return meas(0.0, "no such event in the window")
        if any(v["value_s"] is None for v in vals):
            return unk("at least one part is UNKNOWN")
        status = "UPPER_BOUND" if any(v["status"] == "UPPER_BOUND" for v in vals) else "MEASURED"
        t = meas(round(sum(v["value_s"] for v in vals), 3), "sum of %d part(s)" % len(vals), status)
        if any("clock_corrected_s" in v for v in vals):
            t["clock_corrected_s"] = round(sum(v.get("clock_corrected_s", v["value_s"]) for v in vals), 3)
        return t

    res["summary"] = {"host_down_total": total(reboots, "host_down"),
                      "container_not_running_total": total(reboots + restarts, "container_not_running"),
                      "reboots": len(reboots), "container_restarts_without_reboot": len(restarts),
                      "boots_in_window": len(boots),
                      "journal_entries_read": sum(b["entries"] for b in boots),
                      "events_classified": len(events)}

    c = snap["container"]
    if c is None:
        res["container_now"] = unk("docker inspect data missing from the snapshot")
    else:
        now = {"status": c.get("status"), "started_at": c.get("started_at"),
               "restart_count": c.get("restart_count"), "oom_killed": c.get("oom_killed")}
        st = parse_iso(c.get("started_at"))
        lastc = last(events, "container_started")
        if st is None:
            now["matches_last_start_in_window"] = "UNKNOWN"
            now["reason"] = "StartedAt not parseable"
        elif lastc is None:
            now["matches_last_start_in_window"] = "UNKNOWN"
            now["reason"] = "no container start line in the window"
        else:
            gap = abs(st - lastc["t_us"]) / 1e6
            now["matches_last_start_in_window"] = "YES" if gap <= CONSISTENT_S else "NO"
            now["gap_s"] = round(gap, 3)
            now["reason"] = ("docker StartedAt is the start seen in the window: no restart since"
                             if gap <= CONSISTENT_S else
                             "docker StartedAt differs from the last start in the window: "
                             "the container was started again outside the window")
        res["container_now"] = now

    t0 = events[0]["t_us"] if events else None
    anchor = first(events, "shutdown_requested") or first(events, "container_stopped")
    if anchor:
        t0 = anchor["t_us"]
    tl, prev = [], None
    for e in events:
        tl.append({"utc": iso(e["t_us"]), "t_rel_s": dur(t0, e["t_us"]),
                   "gap_s": dur(prev, e["t_us"]) if prev is not None else None,
                   "boot": e["boot_id"][:8], "kind": e["kind"], "ident": e.get("ident", ""),
                   "text": e.get("msg", "")[:TEXT_MAX]})
        prev = e["t_us"]
    res["timeline"] = tl
    res["reboots"] = reboots
    res["container_restarts"] = restarts
    return res


def fmt_metric(m):
    if not isinstance(m, dict) or "status" not in m:
        return str(m)
    if m["value_s"] is None:
        return "UNKNOWN (%s)" % m["reason"]
    s = "%.3f s [%s] %s" % (m["value_s"], m["status"], m["basis"])
    if "clock_corrected_s" in m:
        s += "; clock-corrected %.3f s" % m["clock_corrected_s"]
    return s


def render(res, max_monitor=3):
    L = ["incident timeline  window %s -> %s" % (res["window"]["since"], res["window"]["until"]),
         "classification: %s" % res["classification"]]
    for p in res["problems"]:
        L.append("problem: %s" % p)
    s = res["summary"]
    L.append("host down total:             %s" % fmt_metric(s["host_down_total"]))
    L.append("container not running total: %s" % fmt_metric(s["container_not_running_total"]))
    if "reboots" in s:
        L.append("reboots: %d   container restarts without reboot: %d   journal entries read: %d   events: %d"
                 % (s["reboots"], s["container_restarts_without_reboot"], s["journal_entries_read"],
                    s["events_classified"]))
    for i, r in enumerate(res["reboots"], 1):
        L.append("")
        L.append("reboot %d: %s  (boot %s -> %s)" % (i, r["classification"], r["old_boot"], r["new_boot"]))
        for k in ("host_down", "container_not_running", "shutdown_duration", "request_to_container_stop",
                  "boot_to_network_online", "boot_to_container_start",
                  "container_start_to_first_monitor_check"):
            L.append("  %-40s %s" % (k, fmt_metric(r[k])))
        if "first_monitor_check_text" in r:
            L.append("  %-40s %s" % ("first_monitor_check_text", r["first_monitor_check_text"]))
        L.append("  %-40s %s" % ("clock_steps", json.dumps(r["clock_steps"]) if r["clock_steps"] else "none"))
        L.append("  %-40s %s" % ("oom_kill_seen_before", r["oom_kill_seen_before"]))
    for i, r in enumerate(res["container_restarts"], 1):
        L.append("")
        L.append("container restart %d (boot %s): %s" % (i, r["boot"], fmt_metric(r["container_not_running"])))
        L.append("  operator command before: %s   oom kill before: %s"
                 % (r["operator_command_before"], r["oom_kill_seen_before"]))
    L.append("")
    c = res["container_now"]
    if "status" in c and c.get("value_s", 0) is None:
        L.append("container now: %s" % fmt_metric(c))
    else:
        L.append("container now: status=%s started_at=%s restart_count=%s; matches last start in window: %s (%s)"
                 % (c["status"], c["started_at"], c["restart_count"], c["matches_last_start_in_window"],
                    c["reason"]))
    L.append("")
    L.append("%-28s %10s %9s %-8s %-22s %s" % ("UTC", "T+ (s)", "gap (s)", "boot", "event", "text"))
    mon = {}
    for e in res["timeline"]:
        if e["kind"] == "monitor_check":
            mon[e["boot"]] = mon.get(e["boot"], 0) + 1
            if mon[e["boot"]] > max_monitor:
                continue
        L.append("%-28s %10s %9s %-8s %-22s %s" % (
            e["utc"], "%.3f" % e["t_rel_s"], "" if e["gap_s"] is None else "%.3f" % e["gap_s"],
            e["boot"], e["kind"], e["text"]))
    hidden = sum(max(0, n - max_monitor) for n in mon.values())
    if hidden:
        L.append("(%d further monitor_check lines not shown; all are in the JSON result)" % hidden)
    return "\n".join(L) + "\n"


def cmd_build(a):
    res = build(load_snapshot(a.snapshot))
    body = json.dumps(res, indent=1, sort_keys=True) + "\n"
    if a.json_out:
        with open(a.json_out, "w") as f:
            f.write(body)
    text = render(res)
    if a.text_out:
        with open(a.text_out, "w") as f:
            f.write(text)
    sys.stdout.write(body if a.print_json else text)
    if a.json_out:
        print("result sha256: %s  %s" % (hashlib.sha256(body.encode()).hexdigest(), a.json_out))
    return 3 if res["classification"] == "UNKNOWN" else 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect", help="save a redacted snapshot folder (read-only on the host)")
    c.add_argument("--since", required=True, help='UTC, e.g. "2026-01-31 18:00:00"')
    c.add_argument("--until", required=True, help="UTC")
    c.add_argument("--container", default="postfiatd")
    c.add_argument("--out", required=True, metavar="DIR", help="snapshot folder to write")
    c.add_argument("--docker-cmd", default="docker", help='e.g. "sudo docker"')
    c.add_argument("--journalctl-cmd", default="journalctl")
    c.add_argument("--monitor-regex", default=DEFAULT_MONITOR,
                   help="regex on the log identifier of your monitoring jobs")
    c.set_defaults(fn=cmd_collect)
    b = sub.add_parser("build", help="offline: snapshot folder -> timeline")
    b.add_argument("snapshot", metavar="DIR")
    b.add_argument("--json-out", metavar="FILE", help="write the JSON result to FILE")
    b.add_argument("--text-out", metavar="FILE", help="write the text timeline to FILE")
    b.add_argument("--print-json", action="store_true", help="print JSON instead of text")
    b.set_defaults(fn=cmd_build)
    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
