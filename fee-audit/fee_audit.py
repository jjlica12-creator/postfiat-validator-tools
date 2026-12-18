#!/usr/bin/env python3
"""fee_audit.py - read-only fee and reserve settings audit for a postfiatd / rippled-family node.

Two steps, so the grading can be repeated anywhere from the saved snapshot:

  collect  asks a local admin RPC and a public RPC four read-only questions
           (server_info, server_state, fee, ledger_entry for the FeeSettings object),
           keeps only the fee-related fields and writes one snapshot file.
  build    grades a snapshot offline against an expected-values file and writes result.json.
           Every number in the printed report is a field of result.json.

Grades: PASS, WARN, FAIL, UNKNOWN. Missing or unreadable data is UNKNOWN, never PASS.
Exit code of build: 0 PASS, 1 WARN, 2 FAIL, 3 UNKNOWN (worst check wins; FAIL outranks UNKNOWN).

Python 3 standard library only. It sends no transactions and changes nothing on the node.
"""
import argparse
import json
import shlex
import subprocess
import sys
import time
import urllib.request

VERSION = "1.0.0"

# Ledger index of the single FeeSettings object (the same on every rippled-family network).
FEE_SETTINGS_INDEX = "4BC50C9B0D8515D3EAAE1E74B29A95804346C491EE1A95BF25E4AAB854A6A651"

# The only RPC methods this tool may send. All four are read-only.
METHODS = ("server_info", "server_state", "fee", "ledger_entry")

RANK = {"PASS": 0, "WARN": 1, "UNKNOWN": 2, "FAIL": 3}
EXIT = {"PASS": 0, "WARN": 1, "FAIL": 2, "UNKNOWN": 3}

# Fields kept from each reply. Everything else (node keys, host id, ports, peers) is dropped
# at collection time, so the snapshot can be shared as it is.
KEEP = {
    "server_info": {"status": 1, "info": {
        "build_version": 1, "load_factor": 1, "network_id": 1, "server_state": 1,
        "validated_ledger": {"age": 1, "base_fee_xrp": 1, "reserve_base_xrp": 1,
                             "reserve_inc_xrp": 1, "seq": 1, "hash": 1}}},
    "server_state": {"status": 1, "state": {
        "build_version": 1, "load_base": 1, "load_factor": 1, "load_factor_server": 1,
        "load_factor_local": 1, "load_factor_net": 1, "load_factor_cluster": 1,
        "load_factor_fee_escalation": 1, "load_factor_fee_queue": 1,
        "load_factor_fee_reference": 1, "network_id": 1, "server_state": 1,
        "validated_ledger": {"base_fee": 1, "reserve_base": 1, "reserve_inc": 1,
                             "seq": 1, "hash": 1, "close_time": 1}}},
    "fee": {"status": 1, "current_ledger_size": 1, "current_queue_size": 1,
            "expected_ledger_size": 1, "max_queue_size": 1, "ledger_current_index": 1,
            "drops": {"base_fee": 1, "median_fee": 1, "minimum_fee": 1, "open_ledger_fee": 1},
            "levels": {"median_level": 1, "minimum_level": 1, "open_ledger_level": 1,
                       "reference_level": 1}},
    "ledger_entry": {"status": 1, "ledger_index": 1, "ledger_hash": 1, "validated": 1, "node": {
        "LedgerEntryType": 1, "Flags": 1, "BaseFee": 1, "ReferenceFeeUnits": 1,
        "ReserveBase": 1, "ReserveIncrement": 1, "BaseFeeDrops": 1,
        "ReserveBaseDrops": 1, "ReserveIncrementDrops": 1}},
}

DEFAULT_CONFIG = {
    "expected": {"base_fee_drops": 10, "reserve_base_drops": 10000000,
                 "reserve_inc_drops": 2000000, "network_id": None},
    "thresholds": {
        "seq_gap_warn": 5, "seq_gap_fail": 100,
        "load_ratio_warn": 1.0, "load_ratio_fail": 1000.0,
        "open_fee_multiple_warn": 1.0, "open_fee_multiple_fail": 1000.0,
        "queue_fill_warn_pct": 10.0, "queue_fill_fail_pct": 90.0,
        "validated_age_warn_s": 20, "validated_age_fail_s": 120,
        "ok_server_states": ["proposing", "validating", "full"],
    },
}


# ---------------------------------------------------------------- small helpers

def num(x):
    """Whole number from an int or a string of digits; anything else is None."""
    if isinstance(x, bool):
        return None
    if isinstance(x, int):
        return x
    if isinstance(x, float):
        return int(x) if x == int(x) else None
    if isinstance(x, str) and x.strip().isdigit():
        return int(x.strip())
    return None


def fnum(x):
    if isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return float(x)
    return None


def hexnum(x):
    """The legacy FeeSettings object stores BaseFee as a hex string ("a" is 10 drops)."""
    if isinstance(x, str) and x.strip():
        try:
            return int(x.strip(), 16)
        except ValueError:
            return None
    return None


def xrp_to_drops(x):
    f = fnum(x)
    if f is None:
        return None
    return int(round(f * 1000000))


def ratio(a, b):
    if a is None or b is None or b <= 0:
        return None
    return round(a / b, 6)


def above(value, warn, fail):
    """PASS up to and including warn, WARN above warn, FAIL above fail, UNKNOWN if missing."""
    if value is None:
        return "UNKNOWN"
    if value > fail:
        return "FAIL"
    if value > warn:
        return "WARN"
    return "PASS"


def keep(obj, spec):
    if spec == 1:
        return obj
    if not isinstance(obj, dict):
        return None
    return {k: keep(obj[k], s) for k, s in spec.items() if k in obj}


# ---------------------------------------------------------------- collect

def rpc_body(method):
    if method not in METHODS:
        raise ValueError("method not allowed: %r" % (method,))
    if method == "ledger_entry":
        return json.dumps({"method": method, "params": [
            {"index": FEE_SETTINGS_INDEX, "ledger_index": "validated"}]})
    return json.dumps({"method": method})


def reduce_reply(method, raw_text):
    """Parse one RPC reply and keep only the whitelisted fields."""
    try:
        res = json.loads(raw_text)["result"]
        if not isinstance(res, dict):
            raise ValueError("result is not an object")
    except Exception:
        return {"status": "error", "error": "unparseable reply"}
    if res.get("status") != "success":
        return {"status": str(res.get("status", "error")),
                "error": str(res.get("error", ""))[:80],
                "error_message": str(res.get("error_message", ""))[:200]}
    return keep(res, KEEP[method])


def ask_exec(cmd, body, timeout):
    p = subprocess.run(shlex.split(cmd), input=body.encode(), stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL, timeout=timeout)
    return p.stdout.decode("utf-8", "replace")


def ask_url(url, body, timeout):
    req = urllib.request.Request(url, data=body.encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def collect_source(ask, timeout):
    replies = {}
    for m in METHODS:
        try:
            replies[m] = reduce_reply(m, ask(rpc_body(m), timeout))
        except Exception as e:  # only the error class is kept: messages can hold addresses
            replies[m] = {"status": "error", "error": "transport: " + type(e).__name__}
    return replies


def cmd_collect(a):
    snap = {"tool": "fee_audit", "tool_version": VERSION,
            "collected_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "sources": {}}
    if a.local_exec:
        snap["sources"]["local"] = {"transport": "exec", "replies": collect_source(
            lambda b, t: ask_exec(a.local_exec, b, t), a.timeout)}
    elif a.local_url:
        snap["sources"]["local"] = {"transport": "url", "replies": collect_source(
            lambda b, t: ask_url(a.local_url, b, t), a.timeout)}
    if a.public_url:
        snap["sources"]["public"] = {"transport": "url", "url": a.public_url,
                                     "replies": collect_source(
                                         lambda b, t: ask_url(a.public_url, b, t), a.timeout)}
    with open(a.out, "w") as f:
        json.dump(snap, f, indent=1, sort_keys=True)
        f.write("\n")
    for name in ("local", "public"):
        src = snap["sources"].get(name)
        if src is None:
            print("%-6s not collected" % name)
        else:
            print("%-6s %s" % (name, " ".join("%s=%s" % (m, src["replies"][m].get("status"))
                                               for m in METHODS)))
    print("snapshot written: %s" % a.out)
    return 0


# ---------------------------------------------------------------- build

def view(replies):
    """Flatten one source's four replies into named numbers. Missing values are None."""
    replies = replies or {}
    st = (replies.get("server_state") or {}).get("state") or {}
    vl = st.get("validated_ledger") or {}
    info = (replies.get("server_info") or {}).get("info") or {}
    ivl = info.get("validated_ledger") or {}
    fee = replies.get("fee") or {}
    drops = fee.get("drops") or {}
    levels = fee.get("levels") or {}
    le = replies.get("ledger_entry") or {}
    node = le.get("node") or {}
    v = {}
    v["rpc_failed"] = sorted(m for m in METHODS
                             if (replies.get(m) or {}).get("status") != "success")
    v["server_state"] = st.get("server_state") if isinstance(st.get("server_state"), str) else None
    v["build_version"] = st.get("build_version") if isinstance(st.get("build_version"), str) else None
    v["network_id"] = num(st.get("network_id"))
    v["seq"] = num(vl.get("seq"))
    v["base_fee_drops"] = num(vl.get("base_fee"))
    v["reserve_base_drops"] = num(vl.get("reserve_base"))
    v["reserve_inc_drops"] = num(vl.get("reserve_inc"))
    v["load_base"] = num(st.get("load_base"))
    v["load_factor"] = num(st.get("load_factor"))
    v["load_factor_server"] = num(st.get("load_factor_server"))
    v["load_factor_fee_escalation"] = num(st.get("load_factor_fee_escalation"))
    v["load_factor_fee_queue"] = num(st.get("load_factor_fee_queue"))
    v["load_factor_fee_reference"] = num(st.get("load_factor_fee_reference"))
    v["load_ratio"] = ratio(v["load_factor"], v["load_base"])
    v["si_validated_age_s"] = num(ivl.get("age"))
    v["si_load_factor"] = fnum(info.get("load_factor"))
    v["si_base_fee_drops"] = xrp_to_drops(ivl.get("base_fee_xrp"))
    v["si_reserve_base_drops"] = xrp_to_drops(ivl.get("reserve_base_xrp"))
    v["si_reserve_inc_drops"] = xrp_to_drops(ivl.get("reserve_inc_xrp"))
    v["fee_base_fee_drops"] = num(drops.get("base_fee"))
    v["minimum_fee_drops"] = num(drops.get("minimum_fee"))
    v["median_fee_drops"] = num(drops.get("median_fee"))
    v["open_ledger_fee_drops"] = num(drops.get("open_ledger_fee"))
    v["reference_level"] = num(levels.get("reference_level"))
    v["minimum_level"] = num(levels.get("minimum_level"))
    v["median_level"] = num(levels.get("median_level"))
    v["open_ledger_level"] = num(levels.get("open_ledger_level"))
    v["open_fee_multiple"] = ratio(v["open_ledger_level"], v["reference_level"])
    v["current_ledger_size"] = num(fee.get("current_ledger_size"))
    v["expected_ledger_size"] = num(fee.get("expected_ledger_size"))
    v["current_queue_size"] = num(fee.get("current_queue_size"))
    v["max_queue_size"] = num(fee.get("max_queue_size"))
    q = ratio(v["current_queue_size"], v["max_queue_size"])
    v["queue_fill_pct"] = None if q is None else round(q * 100, 4)
    v["ledger_current_index"] = num(fee.get("ledger_current_index"))
    # FeeSettings ledger object: legacy form (hex BaseFee) or the newer "...Drops" form.
    v["fs_format"] = None
    v["fs_base_fee_drops"] = v["fs_reserve_base_drops"] = v["fs_reserve_inc_drops"] = None
    v["fs_reference_fee_units"] = None
    if node.get("LedgerEntryType") == "FeeSettings":
        if "BaseFeeDrops" in node:
            v["fs_format"] = "drops"
            v["fs_base_fee_drops"] = num(node.get("BaseFeeDrops"))
            v["fs_reserve_base_drops"] = num(node.get("ReserveBaseDrops"))
            v["fs_reserve_inc_drops"] = num(node.get("ReserveIncrementDrops"))
        elif "BaseFee" in node:
            v["fs_format"] = "legacy"
            v["fs_base_fee_drops"] = hexnum(node.get("BaseFee"))
            v["fs_reserve_base_drops"] = num(node.get("ReserveBase"))
            v["fs_reserve_inc_drops"] = num(node.get("ReserveIncrement"))
            v["fs_reference_fee_units"] = num(node.get("ReferenceFeeUnits"))
    v["fs_ledger_index"] = num(le.get("ledger_index"))
    v["fs_validated"] = le.get("validated") if isinstance(le.get("validated"), bool) else None
    return v


SETTINGS = (("base_fee", "base_fee_drops"), ("reserve_base", "reserve_base_drops"),
            ("reserve_inc", "reserve_inc_drops"))


def source_checks(name, v, present, cfg, add):
    exp, th = cfg["expected"], cfg["thresholds"]
    failed = v["rpc_failed"]
    if not present:
        add(name + ".rpc", "UNKNOWN", {"failed_methods": failed}, None,
            "no %s source in the snapshot" % name)
    else:
        add(name + ".rpc", "UNKNOWN" if failed else "PASS", {"failed_methods": failed},
            {"failed_methods": []},
            "all four read-only calls answered" if not failed else "calls without a usable answer: " + ", ".join(failed))

    st = v["server_state"]
    if st is None:
        s, d = "UNKNOWN", "server state not reported"
    elif st not in th["ok_server_states"]:
        s, d = "WARN", "node is not in a synced state, so its fee view may be stale"
    else:
        s, d = "PASS", "node is synced"
    add(name + ".server_state", s, {"server_state": st}, {"ok_server_states": th["ok_server_states"]}, d)

    age = v["si_validated_age_s"]
    add(name + ".validated_age", above(age, th["validated_age_warn_s"], th["validated_age_fail_s"]),
        {"si_validated_age_s": age},
        {"warn_above_s": th["validated_age_warn_s"], "fail_above_s": th["validated_age_fail_s"]},
        "age of the last validated ledger as server_info reports it")

    if v["fs_format"] is None:
        s, d = "UNKNOWN", "FeeSettings object not readable"
    elif v["fs_validated"] is not True:
        s, d = "WARN", "FeeSettings was read from a ledger that is not marked validated"
    else:
        s, d = "PASS", "FeeSettings read from a validated ledger (%s form)" % v["fs_format"]
    add(name + ".fee_settings", s,
        {"fs_format": v["fs_format"], "fs_validated": v["fs_validated"],
         "fs_ledger_index": v["fs_ledger_index"], "fs_reference_fee_units": v["fs_reference_fee_units"]},
        {"fs_validated": True}, d)

    for label, key in SETTINGS:
        got, want = v["fs_" + key], exp[key]
        if got is None:
            s, d = "UNKNOWN", "value not readable from the FeeSettings object"
        elif got != want:
            s, d = "FAIL", "the ledger's setting differs from the expected value"
        else:
            s, d = "PASS", "matches the expected value"
        add(name + "." + label, s, {"fs_" + key: got}, {key: want}, d)

    # The same three settings as reported by server_state, server_info and fee.
    diffs, compared = [], 0
    for label, key in SETTINGS:
        ref = v["fs_" + key]
        others = [("server_state", v[key]), ("server_info", v["si_" + key])]
        if key == "base_fee_drops":
            others.append(("fee", v["fee_base_fee_drops"]))
        for where, val in others:
            if ref is None or val is None:
                continue
            compared += 1
            if val != ref:
                diffs.append("%s %s=%d vs FeeSettings %d" % (where, label, val, ref))
    same_ledger = v["fs_ledger_index"] is not None and v["fs_ledger_index"] == v["seq"]
    if compared < 7:
        s = "UNKNOWN"
        d = "only %d of 7 comparisons possible (a value is missing)" % compared
        if diffs:
            d += "; differences seen: " + "; ".join(diffs)
    elif diffs and same_ledger:
        s, d = "FAIL", "same ledger, different numbers: " + "; ".join(diffs)
    elif diffs:
        s, d = "WARN", "read at different ledgers, re-run to confirm: " + "; ".join(diffs)
    else:
        s, d = "PASS", "server_state, server_info and fee all agree with the FeeSettings object"
    add(name + ".consistency", s,
        {"comparisons_made": compared, "differences": len(diffs), "seq": v["seq"],
         "fs_ledger_index": v["fs_ledger_index"],
         "base_fee_drops": v["base_fee_drops"], "si_base_fee_drops": v["si_base_fee_drops"],
         "fee_base_fee_drops": v["fee_base_fee_drops"],
         "reserve_base_drops": v["reserve_base_drops"], "si_reserve_base_drops": v["si_reserve_base_drops"],
         "reserve_inc_drops": v["reserve_inc_drops"], "si_reserve_inc_drops": v["si_reserve_inc_drops"]},
        {"comparisons_made": 7, "differences": 0}, d)

    add(name + ".load", above(v["load_ratio"], th["load_ratio_warn"], th["load_ratio_fail"]),
        {"load_ratio": v["load_ratio"], "load_factor": v["load_factor"], "load_base": v["load_base"],
         "load_factor_server": v["load_factor_server"],
         "load_factor_fee_escalation": v["load_factor_fee_escalation"],
         "load_factor_fee_queue": v["load_factor_fee_queue"]},
        {"warn_above": th["load_ratio_warn"], "fail_above": th["load_ratio_fail"]},
        "load_factor / load_base: the multiple of the base fee this node asks for right now")

    add(name + ".open_ledger_fee",
        above(v["open_fee_multiple"], th["open_fee_multiple_warn"], th["open_fee_multiple_fail"]),
        {"open_fee_multiple": v["open_fee_multiple"], "open_ledger_level": v["open_ledger_level"],
         "reference_level": v["reference_level"], "open_ledger_fee_drops": v["open_ledger_fee_drops"],
         "minimum_fee_drops": v["minimum_fee_drops"], "median_fee_drops": v["median_fee_drops"],
         "current_ledger_size": v["current_ledger_size"], "expected_ledger_size": v["expected_ledger_size"]},
        {"warn_above": th["open_fee_multiple_warn"], "fail_above": th["open_fee_multiple_fail"]},
        "open_ledger_level / reference_level: cost to get into the open ledger without queueing")

    add(name + ".queue", above(v["queue_fill_pct"], th["queue_fill_warn_pct"], th["queue_fill_fail_pct"]),
        {"queue_fill_pct": v["queue_fill_pct"], "current_queue_size": v["current_queue_size"],
         "max_queue_size": v["max_queue_size"]},
        {"warn_above_pct": th["queue_fill_warn_pct"], "fail_above_pct": th["queue_fill_fail_pct"]},
        "how full the transaction queue is")

    if exp.get("network_id") is not None:
        got = v["network_id"]
        if got is None:
            s, d = "UNKNOWN", "network id not reported"
        elif got != exp["network_id"]:
            s, d = "FAIL", "this endpoint is on a different network than expected"
        else:
            s, d = "PASS", "expected network"
        add(name + ".network_id", s, {"network_id": got}, {"network_id": exp["network_id"]}, d)


def cross_checks(lv, pv, cfg, add):
    th = cfg["thresholds"]
    gap = None
    if lv["seq"] is not None and pv["seq"] is not None:
        gap = abs(lv["seq"] - pv["seq"])
    add("views.seq_gap", above(gap, th["seq_gap_warn"], th["seq_gap_fail"]),
        {"seq_gap": gap, "local_seq": lv["seq"], "public_seq": pv["seq"]},
        {"warn_above": th["seq_gap_warn"], "fail_above": th["seq_gap_fail"]},
        "distance between the two validated ledgers")

    lt = tuple(lv["fs_" + k] for _, k in SETTINGS)
    pt = tuple(pv["fs_" + k] for _, k in SETTINGS)
    if None in lt or None in pt:
        s, d = "UNKNOWN", "a setting is missing on one side"
    elif lt == pt:
        s, d = "PASS", "both views hold the same base fee and reserves"
    elif gap is not None and gap <= th["seq_gap_warn"]:
        s, d = "FAIL", "the two views are at about the same ledger but hold different settings"
    else:
        s, d = "WARN", "settings differ, but the views are too far apart (or of unknown distance) to compare"
    add("views.settings_agree", s,
        {"local": dict(zip([k for _, k in SETTINGS], lt)), "public": dict(zip([k for _, k in SETTINGS], pt)),
         "seq_gap": gap}, {"equal": True}, d)

    ln, pn = lv["network_id"], pv["network_id"]
    if ln is None or pn is None:
        s, d = "UNKNOWN", "network id missing on one side"
    elif ln != pn:
        s, d = "FAIL", "local node and public endpoint are on different networks"
    else:
        s, d = "PASS", "same network"
    add("views.network_id", s, {"local_network_id": ln, "public_network_id": pn}, {"equal": True}, d)

    lb, pb = lv["build_version"], pv["build_version"]
    if lb is None or pb is None:
        s, d = "UNKNOWN", "build version missing on one side"
    elif lb != pb:
        s, d = "WARN", "different software versions can vote for different fee settings"
    else:
        s, d = "PASS", "same software version"
    add("views.build_version", s, {"local_build_version": lb, "public_build_version": pb}, {"equal": True}, d)

    lm, pm = lv["open_fee_multiple"], pv["open_fee_multiple"]
    w = th["open_fee_multiple_warn"]
    if lm is None or pm is None:
        s, d = "UNKNOWN", "open-ledger fee level missing on one side"
    elif (lm > w) != (pm > w):
        s, d = "WARN", "only one of the two nodes sees an escalated open-ledger fee"
    else:
        s, d = "PASS", "both nodes agree on whether the open-ledger fee is escalated"
    add("views.open_fee_agree", s, {"local_open_fee_multiple": lm, "public_open_fee_multiple": pm},
        {"both_on_same_side_of": w}, d)


def load_config(path):
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if path:
        with open(path) as f:
            user = json.load(f)
        for sec in ("expected", "thresholds"):
            for k, val in (user.get(sec) or {}).items():
                if k not in cfg[sec]:
                    raise ValueError("unknown %s key in config: %s" % (sec, k))
                cfg[sec][k] = val
    for _, k in SETTINGS:
        if num(cfg["expected"][k]) is None:
            raise ValueError("expected.%s must be a whole number of drops" % k)
    return cfg


def build(snap, cfg):
    sources = snap.get("sources") or {}
    views, checks = {}, []

    def add(cid, status, observed, expected, detail):
        checks.append({"id": cid, "status": status, "observed": observed,
                       "expected": expected, "detail": detail})

    for name in ("local", "public"):
        src = sources.get(name)
        views[name] = view((src or {}).get("replies"))
        source_checks(name, views[name], src is not None, cfg, add)
    cross_checks(views["local"], views["public"], cfg, add)
    counts = {k: sum(1 for c in checks if c["status"] == k) for k in ("PASS", "WARN", "FAIL", "UNKNOWN")}
    overall = max((c["status"] for c in checks), key=lambda s: RANK[s])
    return {"tool": "fee_audit", "version": VERSION,
            "snapshot_collected_at_utc": snap.get("collected_at_utc"),
            "public_url": (sources.get("public") or {}).get("url"),
            "config": cfg, "views": views, "checks": checks, "counts": counts,
            "overall": overall, "exit_code": EXIT[overall]}


def render(result):
    out = ["fee_audit %s  snapshot %s" % (result["version"], result["snapshot_collected_at_utc"])]
    for c in result["checks"]:
        obs = " ".join("%s=%s" % (k, json.dumps(val, sort_keys=True))
                       for k, val in sorted((c["observed"] or {}).items()))
        out.append("[%-7s] %-24s %s" % (c["status"], c["id"], obs))
        out.append("%36s%s" % ("", c["detail"]))
    n = result["counts"]
    out.append("OVERALL: %s  (%d pass, %d warn, %d fail, %d unknown)  exit=%d" % (
        result["overall"], n["PASS"], n["WARN"], n["FAIL"], n["UNKNOWN"], result["exit_code"]))
    return "\n".join(out)


def cmd_build(a):
    with open(a.snapshot) as f:
        snap = json.load(f)
    result = build(snap, load_config(a.config))
    with open(a.out, "w") as f:
        json.dump(result, f, indent=1, sort_keys=True)
        f.write("\n")
    print(render(result))
    print("result written: %s" % a.out)
    return result["exit_code"]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("collect", help="read the four RPC answers from each source into one snapshot file")
    c.add_argument("--out", required=True, metavar="FILE", help="snapshot file to write")
    c.add_argument("--local-exec", metavar="CMD",
                   help="command that reads one JSON-RPC request on stdin and prints the reply, e.g. "
                        "\"sudo docker exec -i postfiatd curl -s -m 10 localhost:5005 -d @-\"")
    c.add_argument("--local-url", metavar="URL", help="local admin RPC as an http URL (instead of --local-exec)")
    c.add_argument("--public-url", metavar="URL", help="public JSON-RPC endpoint to compare with")
    c.add_argument("--timeout", type=float, default=15.0)
    b = sub.add_parser("build", help="grade a snapshot offline and write result.json")
    b.add_argument("--snapshot", required=True, metavar="FILE")
    b.add_argument("--config", metavar="FILE", help="expected values and thresholds (JSON)")
    b.add_argument("--out", required=True, metavar="FILE", help="result file to write")
    a = ap.parse_args(argv)
    if a.cmd == "collect":
        return cmd_collect(a)
    if a.cmd == "build":
        return cmd_build(a)
    ap.print_help()
    return 64


if __name__ == "__main__":
    sys.exit(main())
