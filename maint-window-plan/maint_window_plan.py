#!/usr/bin/env python3
"""maint-window-plan: read-only pre-flight planner for a planned validator outage.

It answers one question before a planned host reboot or container restart:
"if this validator is away for N seconds starting now (or in S seconds), is this
a good moment?"  It never restarts, stops or changes anything.

  collect DIR   read facts into a snapshot folder (two server_info samples,
                public VHS agreement record, scoring round list, reboot flag)
  audit DIR     turn a snapshot into a GO / WAIT / NO-GO / UNKNOWN checklist
  selftest      run the fixture cases in fixtures/cases.json

Statuses: GO (fine), WAIT (pick another moment), NO-GO (fix the node first),
UNKNOWN (an input is missing; a missing input is never GO).
Exit code of audit: 0 GO, 1 WAIT, 2 NO-GO, 3 UNKNOWN.

The snapshot holds whitelisted fields only: no keys, no peer addresses.
Python standard library only.
"""
import argparse
import copy
import json
import math
import os
import shlex
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime, timezone

VERSION = "1.0.1"
ORDER = ["GO", "WAIT", "UNKNOWN", "NO-GO"]          # worst wins, left to right
EXIT = {"GO": 0, "WAIT": 1, "NO-GO": 2, "UNKNOWN": 3}
FLAG_INTERVAL = 256
INFO_FIELDS = ["build_version", "server_state", "peers", "validation_quorum",
               "load_factor", "uptime", "complete_ledgers", "time"]
VHS_FIELDS = ["agreement_1h", "agreement_24h", "agreement_30day", "unl",
              "current_index", "server_version", "chain", "partial"]
ROUND_FIELDS = ["round_number", "status", "input_frozen_at"]


# ----------------------------------------------------------------- collect --
def http_json(url, body=None, timeout=15):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "maint-window-plan"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def fetch_server_info(args):
    """Return the whitelisted server_info fields, with the time of the read."""
    t = time.time()
    if args.rpc_cmd:
        out = subprocess.run(shlex.split(args.rpc_cmd), capture_output=True, text=True, timeout=30)
        if out.returncode != 0:
            raise RuntimeError("rpc-cmd exit %d" % out.returncode)
        doc = json.loads(out.stdout)
    else:
        doc = http_json(args.rpc, {"method": "server_info", "params": [{}]})
    info = doc["result"]["info"]
    keep = {k: info[k] for k in INFO_FIELDS if k in info}
    # rippled-family servers leave amendment_blocked out unless it is true
    keep["amendment_blocked"] = bool(info.get("amendment_blocked", False))
    lc = info.get("last_close") or {}
    keep["last_close"] = {k: lc[k] for k in ("proposers", "converge_time_s") if k in lc}
    vl = info.get("validated_ledger") or {}
    keep["validated_ledger"] = {k: vl[k] for k in ("seq", "age") if k in vl}
    return {"fetched_at": round(t, 3), "info": keep}


def attempt(fn):
    try:
        return fn()
    except Exception as e:                                    # recorded, never hidden
        return {"error": "%s: %s" % (type(e).__name__, str(e)[:200])}


def write_json(path, obj):
    with open(path, "w") as f:
        json.dump(obj, f, indent=1, sort_keys=True)
        f.write("\n")


def cmd_collect(args):
    os.makedirs(args.dir, exist_ok=True)
    started = time.time()
    write_json(os.path.join(args.dir, "server_info_1.json"), attempt(lambda: fetch_server_info(args)))

    def vhs():
        rec = http_json("%s/v1/network/validator/%s" % (args.vhs.rstrip("/"), args.key))
        return {"fetched_at": round(time.time(), 3), "record": {k: rec[k] for k in VHS_FIELDS if k in rec}}
    args.key = args.key or os.environ.get("PF_MASTER_KEY")
    if args.key:
        write_json(os.path.join(args.dir, "vhs.json"), attempt(vhs))
    else:
        write_json(os.path.join(args.dir, "vhs.json"), {"error": "no --key or PF_MASTER_KEY given"})

    def rounds():
        doc = http_json("%s/rounds?limit=12" % args.scoring.rstrip("/"))
        return {"fetched_at": round(time.time(), 3),
                "rounds": [{k: r.get(k) for k in ROUND_FIELDS} for r in doc["rounds"]]}
    write_json(os.path.join(args.dir, "rounds.json"), attempt(rounds))

    def reboot():
        flag = args.reboot_flag
        pkgs = []
        if os.path.exists(flag + ".pkgs"):
            with open(flag + ".pkgs") as f:
                pkgs = sorted(set(x.strip() for x in f if x.strip()))
        if not os.path.isdir(os.path.dirname(flag)):
            raise RuntimeError("flag directory not found")
        return {"checked": True, "pending": os.path.exists(flag), "pkgs": pkgs}
    write_json(os.path.join(args.dir, "reboot.json"), attempt(reboot))

    wait = args.sample_seconds - (time.time() - started)
    if wait > 0:
        time.sleep(wait)
    write_json(os.path.join(args.dir, "server_info_2.json"), attempt(lambda: fetch_server_info(args)))
    write_json(os.path.join(args.dir, "meta.json"),
               {"tool_version": VERSION, "collected_at": round(time.time(), 3),
                "sample_seconds": args.sample_seconds})
    print("snapshot written to", args.dir)
    return 0


# ------------------------------------------------------------------- audit --
def load(d, name):
    try:
        with open(os.path.join(d, name)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def num(x):
    """A real number, or None. Booleans and bad strings are not numbers."""
    if isinstance(x, bool) or x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def dig(obj, *path):
    for p in path:
        if not isinstance(obj, dict) or p not in obj:
            return None
        obj = obj[p]
    return obj


def iso_to_epoch(s):
    try:
        dt = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def utc(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def audit(d, p):
    """p: dict of parameters. Returns the result document."""
    s1, s2 = load(d, "server_info_1.json"), load(d, "server_info_2.json")
    vhs, rounds, reboot, meta = (load(d, n) for n in ("vhs.json", "rounds.json", "reboot.json", "meta.json"))
    i2 = s2.get("info") if isinstance(s2.get("info"), dict) else {}
    now = p["now"]
    start = now + p["start_in"]
    away = p["outage_seconds"] + p["resync_seconds"]
    checks, values = [], {"outage_seconds": p["outage_seconds"], "resync_seconds": p["resync_seconds"],
                          "away_seconds": away, "now": now, "start": start}

    def add(cid, name, status, detail):
        checks.append({"id": cid, "name": name, "status": status, "detail": detail})

    # C01 node state
    st = i2.get("server_state")
    if not isinstance(st, str):
        add("C01", "node state", "UNKNOWN", "server_state missing")
    elif st == "proposing":
        add("C01", "node state", "GO", "proposing")
    else:
        add("C01", "node state", "NO-GO", "state is '%s', not proposing: fix the node before planning an outage" % st)

    # C02 validated ledger age
    age = num(dig(i2, "validated_ledger", "age"))
    if age is None:
        add("C02", "validated ledger age", "UNKNOWN", "validated_ledger.age missing")
    elif age <= p["max_ledger_age"]:
        add("C02", "validated ledger age", "GO", "%g s (limit %g s)" % (age, p["max_ledger_age"]))
    else:
        add("C02", "validated ledger age", "NO-GO", "%g s is over the limit %g s: node is behind" % (age, p["max_ledger_age"]))

    # C03 peers
    peers = num(i2.get("peers"))
    if peers is None:
        add("C03", "peers", "UNKNOWN", "peers missing")
    elif peers >= p["min_peers"]:
        add("C03", "peers", "GO", "%d (minimum %d)" % (peers, p["min_peers"]))
    else:
        add("C03", "peers", "WAIT", "%d is under the minimum %d: rejoining may be slow" % (peers, p["min_peers"]))

    # C04 amendment blocked
    ab = i2.get("amendment_blocked")
    if not isinstance(ab, bool):
        add("C04", "amendment blocked", "UNKNOWN", "amendment_blocked missing")
    elif ab:
        add("C04", "amendment blocked", "NO-GO", "node is amendment blocked: it needs an upgrade, not a reboot window")
    else:
        add("C04", "amendment blocked", "GO", "false")

    # C05 measured ledger interval (wall clock between the two samples)
    t1, t2 = num(s1.get("fetched_at")), num(s2.get("fetched_at"))
    q1, q2 = num(dig(s1, "info", "validated_ledger", "seq")), num(dig(i2, "validated_ledger", "seq"))
    interval = None
    if None in (t1, t2, q1, q2):
        add("C05", "ledger interval", "UNKNOWN", "need two server_info samples with time and validated seq")
    elif q2 - q1 < p["min_sample_ledgers"] or t2 <= t1:
        add("C05", "ledger interval", "UNKNOWN",
            "only %d ledgers between samples (need %d)" % (q2 - q1, p["min_sample_ledgers"]))
    else:
        interval = (t2 - t1) / (q2 - q1)
        values.update(sample_seconds=round(t2 - t1, 3), sample_ledgers=int(q2 - q1), interval_s=round(interval, 4))
        if p["min_interval"] <= interval <= p["max_interval"]:
            add("C05", "ledger interval", "GO", "%.4f s per ledger (%d ledgers in %.3f s)" % (interval, q2 - q1, t2 - t1))
        else:
            add("C05", "ledger interval", "WAIT", "%.4f s per ledger is outside %g-%g s: network pace is unusual"
                % (interval, p["min_interval"], p["max_interval"]))

    # C06 expected missed validations
    missed = None
    if interval is None:
        add("C06", "expected missed validations", "UNKNOWN", "no ledger interval")
    else:
        missed = math.ceil(away / interval)
        values["expected_missed"] = missed
        add("C06", "expected missed validations", "GO",
            "%d = ceil((%g s outage + %g s resync) / %.4f s)" % (missed, p["outage_seconds"], p["resync_seconds"], interval))

    # C07 / C08 agreement after the outage
    rec = vhs.get("record") if isinstance(vhs.get("record"), dict) else {}
    for cid, key, label, floor in (("C07", "agreement_24h", "24 h agreement after outage", p["min_24h"]),
                                   ("C08", "agreement_30day", "30-day agreement after outage", p["min_30d"])):
        m, tot = num(dig(rec, key, "missed")), num(dig(rec, key, "total"))
        if missed is None or m is None or tot is None or tot <= 0:
            add(cid, label, "UNKNOWN", "need expected missed validations and VHS %s missed/total" % key)
            continue
        before = 1 - m / tot
        after = 1 - (m + missed) / tot
        values[key] = {"missed": int(m), "total": int(tot), "before": round(before, 6), "after": round(after, 6)}
        text = "%.6f -> %.6f (floor %g); (%d + %d) missed of %d" % (before, after, floor, m, missed, tot)
        add(cid, label, "GO" if after >= floor else "WAIT", text)

    # C09 quorum margin while this validator is away
    prop, quo = num(dig(i2, "last_close", "proposers")), num(i2.get("validation_quorum"))
    if prop is None or quo is None:
        add("C09", "quorum margin while away", "UNKNOWN", "last_close.proposers or validation_quorum missing")
    else:
        margin = int(prop - quo)
        values["quorum_margin"] = margin
        text = "%d other proposers - quorum %d = %d spare" % (prop, quo, margin)
        if margin < p["nogo_margin"]:
            add("C09", "quorum margin while away", "NO-GO", text + ": the network could stall without this node")
        elif margin < p["min_margin"]:
            add("C09", "quorum margin while away", "WAIT", text + " (want at least %d)" % p["min_margin"])
        else:
            add("C09", "quorum margin while away", "GO", text + " (want at least %d)" % p["min_margin"])

    # C10 flag ledgers (every 256th ledger: amendment, fee and negative-UNL votes)
    if interval is None or q2 is None or t2 is None:
        add("C10", "flag ledger clear of outage", "UNKNOWN", "no ledger interval or validated seq")
    else:
        g = p["flag_guard"]
        period = FLAG_INTERVAL * interval
        nxt = (int(q2) // FLAG_INTERVAL + 1) * FLAG_INTERVAL
        eta = t2 + (nxt - q2) * interval
        while eta < start - g:                     # flags that pass before the outage starts
            nxt += FLAG_INTERVAL
            eta += period
        values.update(next_flag_ledger=nxt, next_flag_eta=round(eta, 1),
                      flag_seconds_after_start=round(eta - start, 1))
        if eta > start + away + g:
            add("C10", "flag ledger clear of outage", "GO",
                "next flag ledger %d in about %.0f s after the start; outage + guard needs %.0f s"
                % (nxt, eta - start, away + g))
        elif away + 2 * g >= period:
            add("C10", "flag ledger clear of outage", "GO",
                "outage is too long to fit between flag ledgers (%.0f s apart); flag ledger %d will pass during it"
                % (period, nxt))
        else:
            add("C10", "flag ledger clear of outage", "WAIT",
                "flag ledger %d is due about %.0f s after the start, inside the outage; start %.0f s later instead"
                % (nxt, eta - start, eta + g - start))

    # C11 weekly Dynamic UNL scoring round
    rl = rounds.get("rounds") if isinstance(rounds.get("rounds"), list) else []
    frozen = sorted((iso_to_epoch(r.get("input_frozen_at")), r.get("status"), r.get("round_number"))
                    for r in rl if isinstance(r, dict) and iso_to_epoch(r.get("input_frozen_at")) is not None)
    if len(frozen) < 2:
        add("C11", "scoring round distance", "UNKNOWN", "need at least two scoring rounds with input_frozen_at")
    else:
        period = statistics.median(b[0] - a[0] for a, b in zip(frozen, frozen[1:]))
        last_t, last_status, last_no = frozen[-1]
        nxt_t = last_t + period
        hours = (nxt_t - start) / 3600
        values.update(last_round=last_no, last_round_frozen=round(last_t, 1), round_period_h=round(period / 3600, 3),
                      next_round_expected=round(nxt_t, 1), hours_to_next_round=round(hours, 2))
        text = "round %s frozen %s; next expected %s, %.2f h after the start (guard %g h)" % (
            last_no, utc(last_t), utc(nxt_t), hours, p["round_guard_hours"])
        if last_status != "COMPLETE":
            add("C11", "scoring round distance", "WAIT", "round %s is still %s; wait until it completes" % (last_no, last_status))
        elif hours < p["round_guard_hours"]:
            add("C11", "scoring round distance", "WAIT", text + ": do it after the round instead")
        else:
            add("C11", "scoring round distance", "GO", text)

    # C12 is a host reboot pending (the reason for the window)
    if reboot.get("checked") is not True or not isinstance(reboot.get("pending"), bool):
        add("C12", "reboot-pending state known", "UNKNOWN", "reboot flag was not read")
    elif reboot["pending"]:
        add("C12", "reboot-pending state known", "GO", "reboot pending for: %s" % (", ".join(reboot.get("pkgs") or []) or "(no package list)"))
    else:
        add("C12", "reboot-pending state known", "GO", "no reboot pending: a window is not needed for package updates")

    # C13 snapshot freshness and VHS lag. VHS is read right after sample 1, so its
    # ledger index is compared with sample 1 (not sample 2, taken minutes later).
    col, vidx = num(meta.get("collected_at")), num(rec.get("current_index"))
    if col is None or vidx is None or q1 is None:
        add("C13", "data freshness", "UNKNOWN", "collected_at, VHS current_index or sample 1 validated seq missing")
    else:
        snap_age, lag = start - col, abs(q1 - vidx)
        values.update(snapshot_age_s=round(snap_age, 1), vhs_lag_ledgers=int(lag))
        text = "snapshot is %d s old at the start (limit %g s); VHS is %d ledgers from the node's sample 1 (limit %d)" % (
            round(snap_age) or 0, p["max_snapshot_age"], lag, p["max_vhs_lag"])
        ok = -p["clock_slack"] <= snap_age <= p["max_snapshot_age"] and lag <= p["max_vhs_lag"]
        add("C13", "data freshness", "GO" if ok else "WAIT", text if ok else text + ": collect again")

    overall = max((c["status"] for c in checks), key=ORDER.index)
    return {"tool_version": VERSION, "parameters": p, "values": values, "checks": checks,
            "overall": overall, "exit_code": EXIT[overall]}


def render(res):
    lines = ["maint-window-plan %s   planned start %s   outage %g s + resync %g s" % (
        res["tool_version"], utc(res["values"]["start"]), res["values"]["outage_seconds"], res["values"]["resync_seconds"])]
    for c in res["checks"]:
        lines.append("[%-7s] %s %-30s %s" % (c["status"], c["id"], c["name"], c["detail"]))
    lines.append("OVERALL: %s (exit %d)" % (res["overall"], res["exit_code"]))
    return "\n".join(lines) + "\n"


def params_from(args):
    return {"now": args.now if args.now is not None else round(time.time(), 3),
            "start_in": args.start_in, "outage_seconds": args.outage_seconds,
            "resync_seconds": args.resync_seconds, "max_ledger_age": args.max_ledger_age,
            "min_peers": args.min_peers, "min_sample_ledgers": args.min_sample_ledgers,
            "min_interval": args.min_interval, "max_interval": args.max_interval,
            "min_24h": args.min_24h, "min_30d": args.min_30d, "min_margin": args.min_margin,
            "nogo_margin": args.nogo_margin, "flag_guard": args.flag_guard,
            "round_guard_hours": args.round_guard_hours, "max_snapshot_age": args.max_snapshot_age,
            "max_vhs_lag": args.max_vhs_lag, "clock_slack": args.clock_slack}


def cmd_audit(args):
    res = audit(args.dir, params_from(args))
    out = args.out or args.dir
    os.makedirs(out, exist_ok=True)
    write_json(os.path.join(out, "result.json"), res)
    text = render(res)
    with open(os.path.join(out, "result.txt"), "w") as f:
        f.write(text)
    sys.stdout.write(text)
    return res["exit_code"]


# ---------------------------------------------------------------- selftest --
def apply_patch(snapshot, patch):
    """patch: list of [file, path list, value] ; value "__DELETE__" removes the key,
    file with an empty path and "__DELETE__" removes the whole file."""
    snap = copy.deepcopy(snapshot)
    for fname, path, value in patch:
        if not path:
            if value == "__DELETE__":
                snap.pop(fname, None)
            else:
                snap[fname] = value
            continue
        node = snap[fname]
        for k in path[:-1]:
            node = node[k]
        if value == "__DELETE__":
            node.pop(path[-1], None)
        else:
            node[path[-1]] = value
    return snap


def cmd_selftest(args):
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(args.fixtures or os.path.join(here, "fixtures"), "cases.json")) as f:
        doc = json.load(f)
    base, params, failed = doc["base_snapshot"], doc["parameters"], 0
    for case in doc["cases"]:
        name = case["name"]
        try:
            with tempfile.TemporaryDirectory() as d:
                for fname, content in apply_patch(base, case.get("patch", [])).items():
                    write_json(os.path.join(d, fname), content)
                p = dict(params)
                p.update(case.get("parameters", {}))
                res = audit(d, p)
            got = {c["id"]: c["status"] for c in res["checks"]}
            problems = ["%s expected %s got %s" % (k, v, got.get(k)) for k, v in sorted(case["expect"].items()) if got.get(k) != v]
            if set(got) != set(case["expect"]):
                problems.append("check ids differ: %s" % sorted(set(got) ^ set(case["expect"])))
            if res["overall"] != case["overall"]:
                problems.append("overall expected %s got %s" % (case["overall"], res["overall"]))
            if res["exit_code"] != case["exit_code"]:
                problems.append("exit expected %s got %s" % (case["exit_code"], res["exit_code"]))
            for k, v in sorted(case.get("values", {}).items()):
                if res["values"].get(k) != v:
                    problems.append("value %s expected %r got %r" % (k, v, res["values"].get(k)))
        except Exception as e:                      # a crash is a reported case failure
            problems, got, res = ["CRASH %s: %s" % (type(e).__name__, e)], {}, {"overall": "CRASH", "exit_code": "-"}
        non_go = " ".join("%s=%s" % (k, v) for k, v in sorted(got.items()) if v != "GO") or "none"
        if problems:
            failed += 1
            print("FAIL %-28s %s" % (name, "; ".join(problems)))
        else:
            print("PASS %-28s overall=%s exit=%s non-GO: %s; other %d checks GO" % (
                name, res["overall"], res["exit_code"], non_go, sum(1 for v in got.values() if v == "GO")))
    total = len(doc["cases"])
    print("selftest: %d cases, %d passed, %d failed" % (total, total - failed, failed))
    return 1 if failed else 0


# -------------------------------------------------------------------- main --
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=VERSION)
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("collect", help="read facts into a snapshot folder")
    c.add_argument("dir")
    c.add_argument("--rpc", default="http://127.0.0.1:5005", help="JSON-RPC URL for server_info")
    c.add_argument("--rpc-cmd", help="command that prints a server_info JSON reply (e.g. an admin call through docker exec)")
    c.add_argument("--key", help="validator master public key (or env PF_MASTER_KEY); used only in the VHS URL, not stored")
    c.add_argument("--vhs", default="https://vhs.testnet.postfiat.org")
    c.add_argument("--scoring", default="https://explorer.testnet.postfiat.org/api/scoring")
    c.add_argument("--reboot-flag", default="/var/run/reboot-required")
    c.add_argument("--sample-seconds", type=float, default=120)
    c.set_defaults(fn=cmd_collect)

    a = sub.add_parser("audit", help="checklist from a snapshot folder")
    a.add_argument("dir")
    a.add_argument("--out", help="where result.json and result.txt go (default: the snapshot folder)")
    a.add_argument("--outage-seconds", type=float, required=True, help="planned time the validator is down")
    a.add_argument("--resync-seconds", type=float, default=120, help="allowance to sync and propose again")
    a.add_argument("--start-in", type=float, default=0, help="seconds from now until the outage starts")
    a.add_argument("--now", type=float, help="epoch seconds to treat as now (default: the clock)")
    a.add_argument("--max-ledger-age", type=float, default=10)
    a.add_argument("--min-peers", type=int, default=10)
    a.add_argument("--min-sample-ledgers", type=int, default=5)
    a.add_argument("--min-interval", type=float, default=2.0)
    a.add_argument("--max-interval", type=float, default=6.0)
    a.add_argument("--min-24h", type=float, default=0.99)
    a.add_argument("--min-30d", type=float, default=0.995)
    a.add_argument("--min-margin", type=int, default=3)
    a.add_argument("--nogo-margin", type=int, default=1)
    a.add_argument("--flag-guard", type=float, default=60)
    a.add_argument("--round-guard-hours", type=float, default=24)
    a.add_argument("--max-snapshot-age", type=float, default=900)
    a.add_argument("--max-vhs-lag", type=int, default=40)
    a.add_argument("--clock-slack", type=float, default=5, help="seconds a snapshot may be 'newer' than now")
    a.set_defaults(fn=cmd_audit)

    t = sub.add_parser("selftest", help="run fixtures/cases.json")
    t.add_argument("--fixtures")
    t.set_defaults(fn=cmd_selftest)

    args = ap.parse_args()
    sys.exit(args.fn(args))


if __name__ == "__main__":
    main()
