#!/usr/bin/env python3
"""clocksync.py - read-only clock and time-sync check for a Post Fiat validator host.

  collect  save a snapshot of the host's time-sync state and, optionally, the node's view of time
  grade    grade a snapshot against thresholds.json: OK / WARN / FAIL / UNKNOWN / N/A per rule,
           then the rows of the runbook's decision table that apply
  render   write RUNBOOK.md from runbook.tmpl.md and thresholds.json (--check: compare only)
  replay   grade every case in fixtures/cases.json and compare with the expectations written there

collect changes nothing: it runs `systemctl show`, `timedatectl show`, `chronyc -c tracking`,
`chronyc -c sources`, reads one file under /sys, calls adjtimex(2) with modes=0 (a read), and, with
--live-exec, sends `server_info` and `ledger` (header only) to the node. Source names and addresses
of time servers are not stored. Python 3.8+ standard library only.

Exit codes of grade: 0 all OK, 1 worst is WARN, 2 worst is FAIL, 3 nothing worse than UNKNOWN,
4 bad input.
"""
import argparse
import calendar
import copy
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
RIPPLE_EPOCH = 946684800
STA_UNSYNC = 0x0040
SERVICES = ["chrony", "systemd-timesyncd", "ntp", "ntpd", "ntpsec", "openntpd"]
STATES = ["OK", "WARN", "FAIL", "UNKNOWN", "N/A"]
RPC_ALLOWED = {"server_info": set(), "ledger": {"ledger_index"}}
LEAP_VALUES = ["Normal", "Insert second", "Delete second", "Not synchronised"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
CHANGING = re.compile(r"\b(makestep|burst|settime|set-ntp|set-time|restart|start|stop|enable|disable|"
                      r"reload|install|remove|purge|reboot|shutdown|kill|rm|mv|tee|chmod|chown|sysctl -w)\b")
OPERATOR_LABEL = "**Operator decision, not done here:** "


class BadInput(Exception):
    pass


class Missing(Exception):
    pass


class NotApplicable(Exception):
    pass


# ---------------------------------------------------------------- thresholds

def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def check_condition(rid, level, c):
    if c is None:
        return
    if not isinstance(c, dict) or set(c) != {"op", "value"}:
        raise BadInput(f"{rid}.{level}: needs exactly `op` and `value`")
    op, v = c["op"], c["value"]
    if op in ("ge", "le"):
        if not is_num(v):
            raise BadInput(f"{rid}.{level}: `{op}` needs a number")
    elif op == "eq":
        if not isinstance(v, bool):
            raise BadInput(f"{rid}.{level}: `eq` needs true or false")
    elif op == "in":
        if not isinstance(v, list) or not v or not all(isinstance(x, str) for x in v):
            raise BadInput(f"{rid}.{level}: `in` needs a list of texts")
    else:
        raise BadInput(f"{rid}.{level}: unknown op `{op}`")


def validate(th):
    if not isinstance(th, dict) or th.get("schema") != "clocksync.thresholds.v1":
        raise BadInput("thresholds: schema is not clocksync.thresholds.v1")
    seen = set()
    for r in th.get("rules", []):
        rid = r.get("id")
        if rid in seen:
            raise BadInput(f"duplicate rule id {rid}")
        seen.add(rid)
        if rid not in METRICS:
            raise BadInput(f"rule {rid}: no metric with that name")
        for k in ("title", "source", "unit", "why"):
            if not isinstance(r.get(k), str) or not r[k]:
                raise BadInput(f"rule {rid}: `{k}` missing")
        if r.get("requires") not in (None, "chrony", "node"):
            raise BadInput(f"rule {rid}: `requires` must be null, chrony or node")
        if r.get("warn") is None and r.get("fail") is None:
            raise BadInput(f"rule {rid}: needs a warn or a fail condition")
        check_condition(rid, "warn", r.get("warn"))
        check_condition(rid, "fail", r.get("fail"))
    dseen = set()
    for d in th.get("decisions", []):
        did = d.get("id")
        if did in dseen:
            raise BadInput(f"duplicate decision id {did}")
        dseen.add(did)
        w = d.get("when", {})
        if not w.get("any_unknown") and not w.get("any"):
            raise BadInput(f"decision {did}: empty `when`")
        for a in w.get("any", []):
            if a["rule"] not in seen:
                raise BadInput(f"decision {did}: unknown rule {a['rule']}")
            if not a["states"] or any(s not in ("WARN", "FAIL") for s in a["states"]):
                raise BadInput(f"decision {did}: states must be WARN and/or FAIL")
        for rid in w.get("all_ok", []):
            if rid not in seen:
                raise BadInput(f"decision {did}: unknown rule {rid} in all_ok")
        if not d.get("read_only_checks"):
            raise BadInput(f"decision {did}: no read_only_checks")
        for step in d["read_only_checks"]:
            m = CHANGING.search(step)
            if m:
                raise BadInput(f"decision {did}: read_only_checks contains a changing command (`{m.group(1)}`)")
    return th


def uncovered(th):
    """(rule, state) pairs a rule can grade that no decision row mentions."""
    have = set()
    for d in th["decisions"]:
        for a in d["when"].get("any", []):
            for s in a["states"]:
                have.add((a["rule"], s))
    out = []
    for r in th["rules"]:
        for level, state in (("warn", "WARN"), ("fail", "FAIL")):
            if r.get(level) is not None and (r["id"], state) not in have:
                out.append((r["id"], state))
    return out


def load_thresholds(path, config=None):
    try:
        with open(path) as f:
            th = json.load(f)
    except (OSError, ValueError) as e:
        raise BadInput(f"{path}: {e}")
    if config:
        try:
            with open(config) as f:
                cfg = json.load(f)
        except (OSError, ValueError) as e:
            raise BadInput(f"{config}: {e}")
        apply_config(th, cfg)
    return validate(th)


def apply_config(th, cfg):
    """cfg: {"rules": {"<id>": {"warn": <value>, "fail": <value>}}} - values only, ops stay."""
    by_id = {r["id"]: r for r in th.get("rules", [])}
    if not isinstance(cfg, dict) or set(cfg) - {"rules"}:
        raise BadInput("config: only a `rules` object is allowed")
    for rid, ov in cfg.get("rules", {}).items():
        if rid not in by_id:
            raise BadInput(f"config: unknown rule {rid}")
        for k, v in ov.items():
            if k not in ("warn", "fail"):
                raise BadInput(f"config: {rid}.{k} cannot be changed (only warn and fail values)")
            if by_id[rid].get(k) is None:
                raise BadInput(f"config: {rid} has no {k} level")
            by_id[rid][k] = {"op": by_id[rid][k]["op"], "value": v}


# ---------------------------------------------------------------- snapshot access

def get(s, path):
    cur = s
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            raise Missing(f"{path}: missing")
        cur = cur[part]
    return cur


def num(s, path):
    v = get(s, path)
    if not is_num(v):
        raise Missing(f"{path}: not a number")
    return v


def text(s, path):
    v = get(s, path)
    if not isinstance(v, str) or not v:
        raise Missing(f"{path}: not text")
    return v


def need(s, what):
    """N/A when a part was not collected on purpose; errors inside it stay UNKNOWN."""
    path = {"chrony": "host.chrony", "node": "node"}[what]
    part = get(s, path)
    if not isinstance(part, dict) or not isinstance(part.get("available"), bool):
        raise Missing(f"{path}.available: not true/false")
    if part.get("available") is False:
        raise NotApplicable(part.get("reason") or f"{what} not collected")
    if part.get("error"):
        raise Missing(f"{path}: {part['error']}")


def parse_node_time(v):
    """'2026-Dec-20 01:24:04.108193 UTC' -> unix seconds."""
    m = re.fullmatch(r"(\d{4})-([A-Z][a-z]{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})(\.\d+)? UTC", v)
    if not m or m.group(2) not in MONTHS:
        raise Missing(f"node.server_info.time: cannot parse `{v}`")
    y, mo, d, hh, mm, ss = int(m.group(1)), MONTHS.index(m.group(2)) + 1, int(m.group(3)), int(m.group(4)), int(m.group(5)), int(m.group(6))
    return calendar.timegm((y, mo, d, hh, mm, ss)) + float(m.group(7) or 0)


# ---------------------------------------------------------------- metrics

def m_sync_service_count(s, r):
    v = get(s, "host.services")
    if not isinstance(v, list):
        raise Missing("host.services: not a list")
    return len([x for x in v if isinstance(x, dict) and x.get("active") is True])


def m_kernel_unsync(s, r):
    v = get(s, "host.kernel.unsync")
    if not isinstance(v, bool):
        raise Missing("host.kernel.unsync: not true/false")
    return v


def m_kernel_max_error_ms(s, r):
    return round(num(s, "host.kernel.maxerror_us") / 1000, 3)


def m_chrony_leap_status(s, r):
    v = text(s, "host.chrony.tracking.leap_status")
    if v not in LEAP_VALUES:
        raise Missing(f"host.chrony.tracking.leap_status: `{v}` is not a value chrony prints")
    return v


def m_chrony_abs_offset_ms(s, r):
    return round(abs(num(s, "host.chrony.tracking.system_offset_s")) * 1000, 6)


def m_chrony_root_distance_ms(s, r):
    return round((num(s, "host.chrony.tracking.root_delay_s") / 2 + num(s, "host.chrony.tracking.root_dispersion_s")) * 1000, 6)


def m_chrony_ref_age_s(s, r):
    return round(num(s, "collected_epoch") - num(s, "host.chrony.tracking.ref_time_epoch"), 1)


def m_chrony_reachable_sources(s, r):
    v = get(s, "host.chrony.sources")
    if not isinstance(v, list):
        raise Missing("host.chrony.sources: not a list")
    n = 0
    for x in v:
        if not isinstance(x, dict) or not is_num(x.get("reach")):
            raise Missing("host.chrony.sources: a row has no numeric `reach`")
        if x["reach"] > 0:
            n += 1
    return n


def m_chrony_stratum(s, r):
    v = num(s, "host.chrony.tracking.stratum")
    return 16 if v == 0 else v


def m_node_vs_host_clock_ms(s, r):
    sent, got = num(s, "node.rpc_sent_epoch"), num(s, "node.rpc_received_epoch")
    trip = (got - sent) * 1000
    limit = r.get("params", {}).get("max_round_trip_ms", 1000)
    if trip < 0 or trip > limit:
        raise Missing(f"node: round trip {round(trip, 1)} ms is outside 0..{limit} ms, too coarse to compare")
    node = parse_node_time(text(s, "node.server_info.time"))
    return round(abs(node - (sent + got) / 2) * 1000, 1)


def m_close_time_offset_s(s, r):
    info = get(s, "node.server_info")
    if not isinstance(info, dict):
        raise Missing("node.server_info: not an object")
    v = info.get("close_time_offset", 0)
    if not isinstance(v, int) or isinstance(v, bool):
        raise Missing("node.server_info.close_time_offset: not a whole number")
    if v >= 2 ** 31:
        v -= 2 ** 32
    return abs(v)


def _newest(s):
    v = get(s, "node.ledgers")
    if not isinstance(v, list) or not v:
        raise Missing("node.ledgers: empty")
    for x in v:
        if not isinstance(x, dict) or not all(isinstance(x.get(k), int) and not isinstance(x.get(k), bool) for k in ("seq", "close_time", "close_flags")):
            raise Missing("node.ledgers: a row lacks whole-number seq, close_time or close_flags")
    return max(v, key=lambda x: x["seq"])


def m_close_time_ahead_s(s, r):
    return round(_newest(s)["close_time"] + RIPPLE_EPOCH - num(s, "node.newest_read_epoch"), 1)


def m_validated_close_lag_s(s, r):
    return round(num(s, "node.newest_read_epoch") - (_newest(s)["close_time"] + RIPPLE_EPOCH), 1)


def m_no_consensus_time_pct(s, r):
    _newest(s)
    v = s["node"]["ledgers"]
    least = r.get("params", {}).get("min_ledgers", 10)
    if len(v) < least:
        raise Missing(f"node.ledgers: {len(v)} ledgers, fewer than min_ledgers {least}")
    return round(100 * len([x for x in v if x["close_flags"] & 1]) / len(v), 2)


def m_clocksource(s, r):
    return text(s, "host.clocksource.current")


METRICS = {k[2:]: v for k, v in list(globals().items()) if k.startswith("m_")}


# ---------------------------------------------------------------- grading

def holds(c, v):
    op, t = c["op"], c["value"]
    if op == "ge":
        return v >= t
    if op == "le":
        return v <= t
    if op == "eq":
        return v == t
    return v in t


def grade_rule(r, s):
    res = {"id": r["id"], "state": "OK", "observed": None, "unit": r["unit"], "warn": r.get("warn"), "fail": r.get("fail"), "reason": ""}
    try:
        if r.get("requires"):
            need(s, r["requires"])
        v = METRICS[r["id"]](s, r)
        res["observed"] = v
        for level, state in (("fail", "FAIL"), ("warn", "WARN")):
            c = r.get(level)
            if c is None:
                continue
            if holds(c, v):
                res["state"] = state
                break
    except NotApplicable as e:
        res["state"], res["reason"] = "N/A", str(e)
    except Missing as e:
        res["state"], res["reason"], res["observed"] = "UNKNOWN", str(e), None
    return res


def decide(th, rules):
    st = {x["id"]: x["state"] for x in rules}
    out = []
    for d in th["decisions"]:
        w = d["when"]
        hit = bool(w.get("any_unknown")) and "UNKNOWN" in st.values()
        hit = hit or any(st[a["rule"]] in a["states"] for a in w.get("any", []))
        if hit and all(st[rid] in ("OK", "N/A") for rid in w.get("all_ok", [])):
            out.append(d["id"])
    return out


def grade(th, s):
    if not isinstance(s, dict) or s.get("schema") != "clocksync.snapshot.v1":
        raise BadInput("snapshot: schema is not clocksync.snapshot.v1")
    rules = [grade_rule(r, s) for r in th["rules"]]
    count = {k: len([x for x in rules if x["state"] == k]) for k in STATES}
    if count["FAIL"]:
        code, worst = 2, "FAIL"
    elif count["WARN"]:
        code, worst = 1, "WARN"
    elif count["UNKNOWN"]:
        code, worst = 3, "UNKNOWN"
    else:
        code, worst = 0, "OK"
    return {"schema": "clocksync.result.v1", "snapshot_collected_at": s.get("collected_at"), "rules": rules,
            "decisions": decide(th, rules), "summary": dict(count, worst=worst, exit_code=code, rules=len(rules))}


def cond_text(c):
    if c is None:
        return "-"
    op, v = c["op"], c["value"]
    if op == "ge":
        return f">= {v}"
    if op == "le":
        return f"<= {v}"
    if op == "eq":
        return f"is {str(v).lower()}"
    return "is " + " or ".join(f'"{x}"' for x in v)


def result_lines(th, res):
    by = {d["id"]: d for d in th["decisions"]}
    out = []
    for x in res["rules"]:
        obs = "-" if x["observed"] is None else (str(x["observed"]).lower() if isinstance(x["observed"], bool) else str(x["observed"]))
        line = f"{x['state']:<8}{x['id']:<26} observed={obs} {x['unit']}  warn {cond_text(x['warn'])}  fail {cond_text(x['fail'])}"
        if x["reason"]:
            line += f"  ({x['reason']})"
        out.append(line)
    for did in res["decisions"]:
        d = by[did]
        out.append(f"DECISION {did}: {d['symptom']}")
        out.append(f"  meaning: {d['meaning']}")
        for step in d["read_only_checks"]:
            out.append(f"  read-only check: {step}")
        for step in d["operator_decisions"]:
            out.append(f"  OPERATOR DECISION, NOT DONE HERE: {step}")
    c = res["summary"]
    out.append(f"TOTAL rules={c['rules']} OK={c['OK']} WARN={c['WARN']} FAIL={c['FAIL']} UNKNOWN={c['UNKNOWN']} N/A={c['N/A']} decisions={len(res['decisions'])} worst={c['worst']} exit={c['exit_code']}")
    return out


# ---------------------------------------------------------------- render

def render(th, template):
    cell = lambda t: t.replace("|", "\\|")
    sig = ["| Rule | What it reads | Why it matters |", "| --- | --- | --- |"]
    thr = ["| Rule | Unit | WARN when | FAIL when | Needs |", "| --- | --- | --- | --- | --- |"]
    for r in th["rules"]:
        sig.append(f"| `{r['id']}`<br>{cell(r['title'])} | {cell(r['source'])} | {cell(r['why'])} |")
        extra = "".join(f"; {k} = {v}" for k, v in sorted(r.get("params", {}).items()))
        thr.append(f"| `{r['id']}` | {r['unit']} | {cell(cond_text(r.get('warn')))} | {cell(cond_text(r.get('fail')))} | {(r.get('requires') or 'host')}{extra} |")
    dec = []
    for d in th["decisions"]:
        w = d["when"]
        if w.get("any_unknown"):
            when = "any rule is UNKNOWN"
        else:
            when = "; ".join(f"`{a['rule']}` is {' or '.join(a['states'])}" for a in w["any"])
        if w.get("all_ok"):
            when += ", while these are OK or N/A: " + ", ".join(f"`{x}`" for x in w["all_ok"])
        dec.append(f"### {d['id']}. {d['symptom']}")
        dec.append("")
        dec.append(f"**Applies when:** {when}")
        dec.append("")
        dec.append(f"**Meaning:** {d['meaning']}")
        dec.append("")
        dec.append("**Read-only checks:**")
        dec.append("")
        dec.extend(f"- {x}" for x in d["read_only_checks"])
        dec.append("")
        if d["operator_decisions"]:
            dec.extend(f"- {OPERATOR_LABEL}{x}" for x in d["operator_decisions"])
        else:
            dec.append("No step here changes the host.")
        dec.append("")
    base = f"https://github.com/{th['source_repo']}/blob/{th['source_commit']}/"
    facts = ["| Fact | Value | In the source |", "| --- | --- | --- |"]
    for f in th["source_facts"]:
        anchor = "#L" + f["line"].replace("-", "-L")
        facts.append(f"| {cell(f['name'])}: {cell(f['meaning'])} | {cell(f['value'])} | [`{f['constant']}`]({base}{f['file']}{anchor}) |")
    out = template
    for key, lines in (("SIGNALS", sig), ("THRESHOLDS", thr), ("DECISIONS", dec), ("SOURCE_FACTS", facts)):
        mark = "{{" + key + "}}"
        if out.count(mark) != 1:
            raise BadInput(f"template: {mark} must appear exactly once")
        out = out.replace(mark, "\n".join(lines).rstrip("\n"))
    return out.replace("{{SOURCE_COMMIT}}", th["source_commit"][:10])


# ---------------------------------------------------------------- collect

def sh(argv, timeout=15):
    """Run a command without a shell. Returns (exit code, stdout); None = not installed, -1 = timed out."""
    try:
        p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout, universal_newlines=True)
        return p.returncode, p.stdout
    except subprocess.TimeoutExpired:
        return -1, ""
    except OSError:
        return None, ""


def read_adjtimex():
    import ctypes
    L, I = ctypes.c_long, ctypes.c_int

    class Timex(ctypes.Structure):
        _fields_ = [("modes", ctypes.c_uint), ("offset", L), ("freq", L), ("maxerror", L), ("esterror", L), ("status", I),
                    ("constant", L), ("precision", L), ("tolerance", L), ("time_sec", L), ("time_usec", L), ("tick", L),
                    ("ppsfreq", L), ("jitter", L), ("shift", I), ("stabil", L), ("jitcnt", L), ("calcnt", L), ("errcnt", L),
                    ("stbcnt", L), ("tai", I), ("pad", I * 11)]
    t = Timex()
    t.modes = 0
    ret = ctypes.CDLL(None, use_errno=True).adjtimex(ctypes.byref(t))
    if ret < 0:
        raise OSError(ctypes.get_errno(), "adjtimex failed")
    return {"adjtimex_return": ret, "status": t.status, "maxerror_us": t.maxerror, "esterror_us": t.esterror,
            "freq_ppm": round(t.freq / 65536, 3), "tai": t.tai}


def parse_services(out):
    seen, rows = set(), []
    for block in out.split("\n\n"):
        kv = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        if kv.get("Id") and kv["Id"] not in seen and kv.get("LoadState") == "loaded":
            seen.add(kv["Id"])
            rows.append({"id": kv["Id"], "active": kv.get("ActiveState") == "active"})
    return rows


def parse_tracking(out):
    f = out.strip().split(",")
    if len(f) != 14:
        raise ValueError(f"chronyc -c tracking: {len(f)} fields, expected 14")
    return {"stratum": int(f[2]), "ref_time_epoch": float(f[3]), "system_offset_s": float(f[4]), "last_offset_s": float(f[5]),
            "rms_offset_s": float(f[6]), "freq_ppm": float(f[7]), "skew_ppm": float(f[9]), "root_delay_s": float(f[10]),
            "root_dispersion_s": float(f[11]), "update_interval_s": float(f[12]), "leap_status": f[13]}


def parse_sources(out):
    rows = []
    for line in out.strip().splitlines():
        f = line.split(",")
        if len(f) != 10:
            raise ValueError(f"chronyc -c sources: {len(f)} fields, expected 10")
        rows.append({"mode": f[0], "state": f[1], "stratum": int(f[3]), "poll": int(f[4]), "reach": int(f[5], 8),
                     "last_rx_s": int(f[6]), "offset_s": float(f[8]), "error_s": float(f[9])})
    return rows


def rpc(live_exec, method, params):
    if method not in RPC_ALLOWED or set(params) - RPC_ALLOWED[method]:
        raise BadInput(f"refusing to send {method} {sorted(params)}: not on the read-only list")
    req = json.dumps({"method": method, "params": [params]})
    p = subprocess.run(live_exec, shell=True, input=req, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20, universal_newlines=True)
    res = json.loads(p.stdout)["result"]
    if res.get("status") != "success":
        raise ValueError(f"{method}: {res.get('error', 'no success status')}")
    return res


def ledger_row(res):
    l = res["ledger"]
    return {"seq": int(l["ledger_index"]), "close_time": l["close_time"], "parent_close_time": l["parent_close_time"],
            "close_flags": l["close_flags"], "close_time_resolution": l["close_time_resolution"]}


def collect_node(live_exec, ledgers, clock=time.time, call=rpc):
    node = {"available": True}
    try:
        t0 = clock()
        info = call(live_exec, "server_info", {})["info"]
        t1 = clock()
        node["rpc_sent_epoch"], node["rpc_received_epoch"] = round(t0, 6), round(t1, 6)
        keep = {k: info[k] for k in ("time", "build_version", "server_state") if k in info}
        vl = info.get("validated_ledger") or {}
        if "close_time_offset" in vl:
            keep["close_time_offset"] = vl["close_time_offset"]
        keep["validated_seq"], keep["validated_age"] = vl.get("seq"), vl.get("age")
        node["server_info"] = keep
        newest = ledger_row(call(live_exec, "ledger", {"ledger_index": "validated"}))
        node["newest_read_epoch"] = round(clock(), 6)
        rows = [newest]
        for seq in range(newest["seq"] - 1, newest["seq"] - ledgers, -1):
            rows.append(ledger_row(call(live_exec, "ledger", {"ledger_index": seq})))
        node["ledgers"] = rows
    except BadInput:
        raise
    except Exception as e:  # a failed call must show as UNKNOWN, never as OK
        node["error"] = f"{type(e).__name__}: {e}"[:200]
    return node


def collect(live_exec=None, ledgers=20, run=sh, adjtimex=read_adjtimex, read=None, clock=time.time, call=rpc):
    read = read or (lambda p: open(p).read())
    now = clock()
    snap = {"schema": "clocksync.snapshot.v1", "collected_epoch": round(now, 6),
            "collected_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), "host": {}}
    host = snap["host"]
    code, out = run(["systemctl", "show", "-p", "Id", "-p", "LoadState", "-p", "ActiveState"] + SERVICES)
    if code is not None and out.strip():
        host["services"] = parse_services(out)
    try:
        k = adjtimex()
        k["unsync"] = bool(k["status"] & STA_UNSYNC)
        host["kernel"] = k
    except Exception as e:
        host["kernel"] = {"error": f"{type(e).__name__}: {e}"[:200]}
    code, out = run(["timedatectl", "show"])
    if code == 0:
        kv = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
        host["timedatectl"] = {k: kv[k] for k in ("NTP", "NTPSynchronized", "LocalRTC", "Timezone") if k in kv}
    try:
        base = "/sys/devices/system/clocksource/clocksource0/"
        host["clocksource"] = {"current": read(base + "current_clocksource").strip(), "available": read(base + "available_clocksource").split()}
    except OSError as e:
        host["clocksource"] = {"error": type(e).__name__}
    code, out = run(["chronyc", "-c", "tracking"])
    if code is None:
        host["chrony"] = {"available": False, "reason": "chronyc is not installed"}
    else:
        ch = host["chrony"] = {"available": True}
        try:
            if code != 0:
                raise ValueError(f"chronyc -c tracking exited {code}")
            ch["tracking"] = parse_tracking(out)
            code2, out2 = run(["chronyc", "-c", "sources"])
            if code2 != 0:
                raise ValueError(f"chronyc -c sources exited {code2}")
            ch["sources"] = parse_sources(out2)
        except (ValueError, IndexError) as e:
            ch["error"] = str(e)[:200]
    if live_exec:
        snap["node"] = collect_node(live_exec, ledgers, clock, call)
    else:
        snap["node"] = {"available": False, "reason": "node not asked (no --live-exec)"}
    return snap


# ---------------------------------------------------------------- replay

def patched(base, patch):
    s = copy.deepcopy(base)
    for path, value in patch:
        cur, parts = s, path.split(".")
        for part in parts[:-1]:
            cur = cur[int(part)] if isinstance(cur, list) else cur[part]
        last = int(parts[-1]) if isinstance(cur, list) else parts[-1]
        if value == "$delete":
            del cur[last]
        else:
            cur[last] = value
    return s


def replay(th, cases_doc, fixtures_dir):
    """Returns (lines, failures, per-case results)."""
    bases, lines, failures, results = {}, [], 0, []
    for c in cases_doc["cases"]:
        b = c.get("base", "healthy")
        if b not in bases:
            with open(os.path.join(fixtures_dir, "base", b + ".json")) as f:
                bases[b] = json.load(f)
        try:
            res = grade(th, patched(bases[b], c.get("patch", [])))
        except Exception as e:  # a case that makes the grader crash is a failed case, and is reported as one
            failures += 1
            lines.append(f"FAIL case {c['name']}: grading crashed with {type(e).__name__}")
            continue
        want = dict(cases_doc["base_states"][b])
        want.update(c.get("expect", {}))
        got = {x["id"]: x["state"] for x in res["rules"]}
        ok = got == want and res["decisions"] == c.get("decisions", []) and res["summary"]["exit_code"] == c["exit"]
        if not ok:
            failures += 1
            diff = {k: (want.get(k), got.get(k)) for k in sorted(set(want) | set(got)) if want.get(k) != got.get(k)}
            lines.append(f"FAIL case {c['name']}: states (want, got) {diff}; decisions want {c.get('decisions', [])} got {res['decisions']}; exit want {c['exit']} got {res['summary']['exit_code']}")
        results.append((c, res))
    return lines, failures, results


def coverage(th, results):
    """What the cases must show for every rule: each state it can grade, and both sides of each number."""
    lacking = []
    for r in th["rules"]:
        rows = [(c, next(x for x in res["rules"] if x["id"] == r["id"])) for c, res in results]
        states = {x["state"] for _, x in rows}
        want = ["OK", "UNKNOWN"] + (["WARN"] if r.get("warn") else []) + (["FAIL"] if r.get("fail") else []) + (["N/A"] if r.get("requires") else [])
        lacking += [f"{r['id']}: no case grades it {s}" for s in want if s not in states]
        for level in ("warn", "fail"):
            c = r.get(level)
            if c is None or c["op"] not in ("ge", "le"):
                continue
            obs = [x["observed"] for _, x in rows if is_num(x["observed"])]
            if c["value"] not in obs:
                lacking.append(f"{r['id']}: no case exactly at the {level} value {c['value']}")
            step = max(abs(c["value"]) * 0.01, 1) if c["value"] else 1
            near = [v for v in obs if (0 < c["value"] - v <= step if c["op"] == "ge" else 0 < v - c["value"] <= step)]
            if not near:
                lacking.append(f"{r['id']}: no case just on the safe side of the {level} value {c['value']}")
    used = {d for c, res in results for d in res["decisions"]}
    lacking += [f"decision {d['id']}: no case reaches it" for d in th["decisions"] if d["id"] not in used]
    return lacking


# ---------------------------------------------------------------- command line

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--thresholds", default=os.path.join(HERE, "thresholds.json"))
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("collect")
    c.add_argument("--live-exec", help="command that takes one JSON-RPC request on standard input and prints the response")
    c.add_argument("--ledgers", type=int, default=20, help="validated ledger headers to read (default 20)")
    c.add_argument("--out", required=True)
    g = sub.add_parser("grade")
    g.add_argument("--snapshot", required=True)
    g.add_argument("--config")
    g.add_argument("--out")
    r = sub.add_parser("render")
    r.add_argument("--check", action="store_true")
    sub.add_parser("replay")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "collect":
            if not 1 <= a.ledgers <= 200:
                raise BadInput("--ledgers must be 1..200")
            snap = collect(a.live_exec, a.ledgers)
            with open(a.out, "w") as f:
                json.dump(snap, f, indent=1, sort_keys=True)
                f.write("\n")
            print(f"snapshot written: {a.out} (services={len(snap['host'].get('services', []))} chrony={snap['host']['chrony']['available']} node={snap['node']['available']} ledgers={len(snap['node'].get('ledgers', []))})")
            return 0
        if a.cmd == "grade":
            th = load_thresholds(a.thresholds, a.config)
            try:
                with open(a.snapshot) as f:
                    snap = json.load(f)
            except (OSError, ValueError) as e:
                raise BadInput(f"{a.snapshot}: {e}")
            res = grade(th, snap)
            if a.out:
                with open(a.out, "w") as f:
                    json.dump(res, f, indent=1, sort_keys=True)
                    f.write("\n")
            print("\n".join(result_lines(th, res)))
            return res["summary"]["exit_code"]
        if a.cmd == "render":
            th = load_thresholds(a.thresholds)
            with open(os.path.join(HERE, "runbook.tmpl.md")) as f:
                doc = render(th, f.read())
            target = os.path.join(HERE, "RUNBOOK.md")
            if a.check:
                with open(target) as f:
                    same = f.read() == doc
                print("RUNBOOK.md matches thresholds.json and the template" if same else "RUNBOOK.md is OUT OF DATE: run `clocksync.py render`")
                return 0 if same else 1
            with open(target, "w") as f:
                f.write(doc)
            print(f"RUNBOOK.md written ({len(th['rules'])} rules, {len(th['decisions'])} decision rows)")
            return 0
        if a.cmd == "replay":
            th = load_thresholds(a.thresholds)
            fx = os.path.join(HERE, "fixtures")
            with open(os.path.join(fx, "cases.json")) as f:
                cases = json.load(f)
            lines, failures, results = replay(th, cases, fx)
            lack = coverage(th, results) + [f"{rid} {st}: no decision row" for rid, st in uncovered(th)]
            print("\n".join(lines + [f"LACKING {x}" for x in lack]) if lines or lack else "", end="\n" if lines or lack else "")
            print(f"REPLAY cases={len(results)} passed={len(results) - failures} failed={failures} coverage_gaps={len(lack)}")
            return 1 if failures or lack else 0
        ap.print_help()
        return 4
    except BadInput as e:
        print(f"bad input: {e}", file=sys.stderr)
        return 4


if __name__ == "__main__":
    sys.exit(main())
