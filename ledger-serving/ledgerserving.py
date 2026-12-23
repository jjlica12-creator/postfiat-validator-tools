#!/usr/bin/env python3
"""ledgerserving.py - how much ledger data a postfiatd node serves to its peers.

Reads the `processLedgerRequest:` lines of the `Protocol` partition in a
postfiatd (rippled-family) debug.log and reports, per local peer id and per
hour: requests, node IDs asked, nodes returned, fill ratio, query depth,
requests per second, failed lookups and each peer's share of the total.

    python3 ledgerserving.py parse debug.log-20261222-210001 \
        --json result.json --peers peers.csv --report REPORT.md

Input may be plain text, .gz, or "-" for stdin. Python 3 standard library only.
Read-only: it writes nothing but the output files you name.
"""
import argparse
import csv
import gzip
import io
import json
import re
import sys

VERSION = "1.0"

MONTHS = {"Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
          "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12}

# Limits in postfiatd src/xrpld/overlay/detail/Tuning.h
SOFT_MAX_REPLY_NODES = 8192
HARD_MAX_REPLY_NODES = 12288

MARK = "processLedgerRequest:"

LINE_RE = re.compile(
    r"^(\d{4})-([A-Z][a-z]{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})(?:\.\d+)? UTC "
    r"Protocol:([A-Z]{3}) \[(\d+)\] processLedgerRequest: (.*)$")
REQ_RE = re.compile(
    r"^Got request for (\d+) nodes at depth (\d+), return (\d+) nodes$")
EXC_RE = re.compile(
    r"^getNodeFat with nodeId (.*) and ledger info type (.+?) "
    r"throws exception: (.*)$")

# Messages of processLedgerRequest other than the request line and the
# exception line. kind -> (exact text, counts as a failed lookup)
FIXED = {
    "returns_false": ("getNodeFat returns false", True),
    "no_map": ("Unable to find map", True),
    "invalid_type": ("Invalid ledger info type", True),
    "send_queue": ("Large send queue", False),
    "too_busy": ("Too busy", False),
}
FAIL_KINDS = ("exception", "returns_false", "no_map", "invalid_type")
REFUSED_KINDS = ("send_queue", "too_busy")
BURST_BANDS = ((1, 1, "1"), (2, 5, "2-5"), (6, 10, "6-10"),
               (11, 50, "11-50"), (51, None, "51+"))


def classify(line):
    """Return (kind, fields) for one log line.

    kind: "ignored" (not a processLedgerRequest line), "malformed" (has the
    marker but not the expected line shape), "request", "exception", one of
    FIXED, or "other" (a processLedgerRequest message this tool does not
    count, such as trace lines).
    """
    if MARK not in line:
        return "ignored", None
    m = LINE_RE.match(line.rstrip("\r\n"))
    if not m:
        return "malformed", None
    year, mon, day, hh, mm, ss, sev, peer, msg = m.groups()
    if mon not in MONTHS:
        return "malformed", None
    f = {
        "day": "%s-%02d-%s" % (year, MONTHS[mon], day),
        "hour": hh,
        "second": "%s-%02d-%s %s:%s:%s" % (year, MONTHS[mon], day, hh, mm, ss),
        "sev": sev,
        "peer": int(peer),
    }
    r = REQ_RE.match(msg)
    if r:
        f["asked"] = int(r.group(1))
        f["depth"] = int(r.group(2))
        f["returned"] = int(r.group(3))
        return "request", f
    e = EXC_RE.match(msg)
    if e:
        info = e.group(2)
        f["no_hash"] = info.endswith(", no hash specified")
        f["info_type"] = info[:-len(", no hash specified")] if f["no_hash"] else info
        what = e.group(3)
        f["reason"] = what.split(":", 1)[0].strip() or "(empty)"
        return "exception", f
    for kind, (text, _) in FIXED.items():
        if msg == text:
            return kind, f
    return "other", f


def ratio(num, den):
    return round(num / den, 4) if den else None


def pct(num, den):
    return round(100.0 * num / den, 2) if den else None


def nearest_rank(sorted_values, p):
    """Nearest-rank percentile of an ascending list (p in 1..100)."""
    if not sorted_values:
        return None
    k = -(-p * len(sorted_values) // 100)      # ceil without floats
    return sorted_values[max(k, 1) - 1]


def seconds_between(a, b):
    """Whole seconds from second-stamp a to b ("YYYY-MM-DD HH:MM:SS")."""
    import calendar
    import time
    fmt = "%Y-%m-%d %H:%M:%S"
    return calendar.timegm(time.strptime(b, fmt)) - calendar.timegm(time.strptime(a, fmt))


def new_bucket():
    return {"requests": 0, "asked": 0, "returned": 0, "empty": 0,
            "failed": 0, "refused": 0}


def analyse(lines):
    """Build the result dictionary from an iterable of log lines."""
    counts = {"lines": 0, "ignored": 0, "malformed": 0, "other": 0, "used": 0}
    tot = new_bucket()
    peers, hours, depths = {}, {}, {}
    kinds = {k: 0 for k in FAIL_KINDS + REFUSED_KINDS}
    exc_types, exc_reasons = {}, {}
    exc_no_hash = 0
    sev = {}
    per_second, peer_second, hour_second, hour_peers = {}, {}, {}, {}
    at_soft = at_hard = 0
    largest = {"returned": -1}
    first = last = None
    failures = []

    for line in lines:
        counts["lines"] += 1
        kind, f = classify(line)
        if kind in ("ignored", "malformed", "other"):
            counts[kind] += 1
            continue
        counts["used"] += 1
        sev[f["sev"]] = sev.get(f["sev"], 0) + 1
        sec = f["second"]
        if first is None or sec < first:
            first = sec
        if last is None or sec > last:
            last = sec
        pid = f["peer"]
        hkey = "%s %s" % (f["day"], f["hour"])
        p = peers.get(pid)
        if p is None:
            p = peers[pid] = new_bucket()
            p["first"] = sec
            p["last"] = sec
            p["depths"] = {}
        if sec < p["first"]:
            p["first"] = sec
        if sec > p["last"]:
            p["last"] = sec
        h = hours.get(hkey)
        if h is None:
            h = hours[hkey] = new_bucket()
            hour_peers[hkey] = set()
            hour_second[hkey] = {}

        if kind == "request":
            asked, returned, depth = f["asked"], f["returned"], f["depth"]
            for b in (tot, p, h):
                b["requests"] += 1
                b["asked"] += asked
                b["returned"] += returned
                if returned == 0:
                    b["empty"] += 1
            d = depths.get(depth)
            if d is None:
                d = depths[depth] = {"requests": 0, "asked": 0, "returned": 0}
            d["requests"] += 1
            d["asked"] += asked
            d["returned"] += returned
            p["depths"][depth] = p["depths"].get(depth, 0) + 1
            hour_peers[hkey].add(pid)
            per_second[sec] = per_second.get(sec, 0) + 1
            peer_second[(pid, sec)] = peer_second.get((pid, sec), 0) + 1
            hour_second[hkey][sec] = hour_second[hkey].get(sec, 0) + 1
            if returned >= HARD_MAX_REPLY_NODES:
                at_hard += 1
            elif returned >= SOFT_MAX_REPLY_NODES:
                at_soft += 1
            if returned > largest["returned"]:
                largest = {"returned": returned, "asked": asked, "depth": depth,
                           "peer": pid, "second": sec}
        else:
            kinds[kind] += 1
            group = "failed" if kind in FAIL_KINDS else "refused"
            for b in (tot, p, h):
                b[group] += 1
            ev = {"second": sec, "peer": pid, "kind": kind}
            if kind == "exception":
                t, r = f["info_type"], f["reason"]
                exc_types[t] = exc_types.get(t, 0) + 1
                exc_reasons[r] = exc_reasons.get(r, 0) + 1
                if f["no_hash"]:
                    exc_no_hash += 1
                ev["info_type"] = t
                ev["reason"] = r
            if kind in FAIL_KINDS and len(failures) < 50:
                failures.append(ev)

    # peers
    peer_max = {}
    for (pid, sec), n in peer_second.items():
        if n > peer_max.get(pid, 0):
            peer_max[pid] = n
    peer_rows = []
    for pid in sorted(peers, key=lambda k: (-peers[k]["requests"], k)):
        p = peers[pid]
        peer_rows.append({
            "peer": pid,
            "requests": p["requests"],
            "share_requests_pct": pct(p["requests"], tot["requests"]),
            "asked": p["asked"],
            "returned": p["returned"],
            "share_returned_pct": pct(p["returned"], tot["returned"]),
            "fill_ratio": ratio(p["returned"], p["asked"]),
            "empty": p["empty"],
            "failed": p["failed"],
            "refused": p["refused"],
            "max_per_second": peer_max.get(pid, 0),
            "depths": {str(k): p["depths"][k] for k in sorted(p["depths"])},
            "first": p["first"],
            "last": p["last"],
            "seen_seconds": seconds_between(p["first"], p["last"]),
        })

    # hours
    hour_rows = []
    for hkey in sorted(hours):
        h = hours[hkey]
        secs = hour_second[hkey]
        hour_rows.append({
            "hour": hkey,
            "requests": h["requests"],
            "asked": h["asked"],
            "returned": h["returned"],
            "fill_ratio": ratio(h["returned"], h["asked"]),
            "empty": h["empty"],
            "failed": h["failed"],
            "refused": h["refused"],
            "peers": len(hour_peers[hkey]),
            "busiest_second": max(secs.values()) if secs else 0,
        })

    # bursts
    per = sorted(per_second.values())
    bands = {}
    for lo, hi, name in BURST_BANDS:
        bands[name] = sum(1 for n in per if n >= lo and (hi is None or n <= hi))
    busiest = None
    if per_second:
        top = max(per_second.values())
        busiest = {"requests": top,
                   "second": min(s for s, n in per_second.items() if n == top)}
    span = seconds_between(first, last) + 1 if first else 0
    top_peer = peer_rows[0] if peer_rows and peer_rows[0]["requests"] else None

    return {
        "tool": "ledgerserving.py " + VERSION,
        "lines": counts,
        "severity": {k: sev[k] for k in sorted(sev)},
        "span": {"first": first, "last": last, "seconds": span},
        "totals": {
            "requests": tot["requests"],
            "asked": tot["asked"],
            "returned": tot["returned"],
            "fill_ratio": ratio(tot["returned"], tot["asked"]),
            "empty": tot["empty"],
            "empty_pct": pct(tot["empty"], tot["requests"]),
            "at_soft_cap": at_soft,
            "at_hard_cap": at_hard,
            "largest_reply": largest if largest["returned"] >= 0 else None,
            "peers": len(peers),
            "requests_per_minute": round(60.0 * tot["requests"] / span, 2) if span else None,
            "top_peer": top_peer["peer"] if top_peer else None,
            "top_peer_share_pct": top_peer["share_requests_pct"] if top_peer else None,
        },
        "depths": {str(k): dict(depths[k],
                                share_requests_pct=pct(depths[k]["requests"], tot["requests"]),
                                fill_ratio=ratio(depths[k]["returned"], depths[k]["asked"]))
                   for k in sorted(depths)},
        "failures": {
            "failed": tot["failed"],
            "refused": tot["refused"],
            "kinds": kinds,
            "exception_info_types": {k: exc_types[k] for k in sorted(exc_types)},
            "exception_reasons": {k: exc_reasons[k] for k in sorted(exc_reasons)},
            "exception_no_hash": exc_no_hash,
            "events": failures,
        },
        "bursts": {
            "active_seconds": len(per),
            "active_pct": pct(len(per), span),
            "p50": nearest_rank(per, 50),
            "p95": nearest_rank(per, 95),
            "p99": nearest_rank(per, 99),
            "max": busiest,
            "bands": bands,
        },
        "peers": peer_rows,
        "hours": hour_rows,
    }


PEER_COLUMNS = ["peer", "requests", "share_requests_pct", "asked", "returned",
                "share_returned_pct", "fill_ratio", "empty", "failed",
                "refused", "max_per_second", "depth_1", "depth_2", "depth_3",
                "depth_other", "first", "last", "seen_seconds"]


def write_peers_csv(result, path):
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(PEER_COLUMNS)
        for p in result["peers"]:
            d = p["depths"]
            other = sum(n for k, n in d.items() if k not in ("1", "2", "3"))
            row = dict(p, depth_1=d.get("1", 0), depth_2=d.get("2", 0),
                       depth_3=d.get("3", 0), depth_other=other)
            w.writerow([row[c] for c in PEER_COLUMNS])   # csv writes None as an empty cell


def show(v):
    return "n/a" if v is None else str(v)


def render_report(result, name):
    t, b, fl = result["totals"], result["bursts"], result["failures"]
    out = []
    a = out.append
    a("# Ledger-serving report")
    a("")
    a("Input: `%s`, read by %s." % (name, result["tool"]))
    a("")
    a("## Summary")
    a("")
    a("| Figure | Value |")
    a("| --- | --- |")
    a("| First and last line (UTC) | %s to %s |" % (show(result["span"]["first"]), show(result["span"]["last"])))
    a("| Span | %d s |" % result["span"]["seconds"])
    a("| Lines read / used / malformed / other | %d / %d / %d / %d |" % (
        result["lines"]["lines"], result["lines"]["used"],
        result["lines"]["malformed"], result["lines"]["other"]))
    a("| Requests answered (`Got request` lines) | %d |" % t["requests"])
    a("| Requests per minute | %s |" % show(t["requests_per_minute"]))
    a("| Node IDs asked | %d |" % t["asked"])
    a("| Nodes returned | %d |" % t["returned"])
    a("| Fill ratio (returned / asked) | %s |" % show(t["fill_ratio"]))
    a("| Requests answered with 0 nodes | %d (%s %%) |" % (t["empty"], show(t["empty_pct"])))
    a("| Replies at the soft cap (%d to %d nodes) | %d |" % (SOFT_MAX_REPLY_NODES, HARD_MAX_REPLY_NODES - 1, t["at_soft_cap"]))
    a("| Replies at the hard cap (%d nodes) | %d |" % (HARD_MAX_REPLY_NODES, t["at_hard_cap"]))
    lr = t["largest_reply"]
    if lr:
        a("| Largest reply | %d nodes for %d asked at depth %d, peer %d, %s |" % (
            lr["returned"], lr["asked"], lr["depth"], lr["peer"], lr["second"]))
    a("| Peers that asked | %d |" % t["peers"])
    a("| Busiest peer | %s (%s %% of requests) |" % (show(t["top_peer"]), show(t["top_peer_share_pct"])))
    a("| Failed lookups (WRN/ERR lines) | %d |" % fl["failed"])
    a("| Refused while busy (debug lines) | %d |" % fl["refused"])
    a("")
    a("## Query depth")
    a("")
    a("| Depth | Requests | Share % | Node IDs asked | Nodes returned | Fill ratio |")
    a("| --- | --- | --- | --- | --- | --- |")
    for k, d in result["depths"].items():
        a("| %s | %d | %s | %d | %d | %s |" % (k, d["requests"], show(d["share_requests_pct"]),
                                              d["asked"], d["returned"], show(d["fill_ratio"])))
    a("")
    a("## Requests per second")
    a("")
    a("Seconds with at least one request: %d of %d (%s %%). In those seconds: "
      "median %s, 95th percentile %s, 99th percentile %s." % (
          b["active_seconds"], result["span"]["seconds"], show(b["active_pct"]),
          show(b["p50"]), show(b["p95"]), show(b["p99"])))
    if b["max"]:
        a("Busiest second: %d requests at %s UTC." % (b["max"]["requests"], b["max"]["second"]))
    a("")
    a("| Requests in one second | Seconds |")
    a("| --- | --- |")
    for _, _, name_ in BURST_BANDS:
        a("| %s | %d |" % (name_, b["bands"][name_]))
    a("")
    a("## Per hour (UTC)")
    a("")
    a("| Hour | Requests | Node IDs asked | Nodes returned | Fill ratio | Empty | Failed | Peers | Busiest second |")
    a("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for h in result["hours"]:
        a("| %s | %d | %d | %d | %s | %d | %d | %d | %d |" % (
            h["hour"], h["requests"], h["asked"], h["returned"], show(h["fill_ratio"]),
            h["empty"], h["failed"], h["peers"], h["busiest_second"]))
    a("")
    a("## Per peer")
    a("")
    a("The peer number is the node's own connection id (the `[...]` prefix of the")
    a("log line). It changes when a peer reconnects and means nothing on another node.")
    a("")
    a("| Peer | Requests | Share % | Node IDs asked | Nodes returned | Share of nodes % | Fill ratio | Empty | Failed | Max per second | First seen | Last seen |")
    a("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for p in result["peers"]:
        a("| %d | %d | %s | %d | %d | %s | %s | %d | %d | %d | %s | %s |" % (
            p["peer"], p["requests"], show(p["share_requests_pct"]), p["asked"],
            p["returned"], show(p["share_returned_pct"]), show(p["fill_ratio"]),
            p["empty"], p["failed"], p["max_per_second"], p["first"], p["last"]))
    a("")
    a("## Failed lookups")
    a("")
    a("| Kind | Lines |")
    a("| --- | --- |")
    for k in FAIL_KINDS + REFUSED_KINDS:
        a("| %s | %d |" % (k, fl["kinds"][k]))
    if fl["exception_info_types"]:
        a("")
        a("Exceptions by ledger info type: " + ", ".join(
            "%s %d" % kv for kv in fl["exception_info_types"].items()) + ".")
        a("Exceptions by reason: " + ", ".join(
            "%s %d" % kv for kv in fl["exception_reasons"].items()) + ".")
        a("Exceptions where the request named no ledger hash: %d." % fl["exception_no_hash"])
    if fl["events"]:
        a("")
        a("| Time (UTC) | Peer | Kind | Info type | Reason |")
        a("| --- | --- | --- | --- | --- |")
        for e in fl["events"]:
            a("| %s | %d | %s | %s | %s |" % (e["second"], e["peer"], e["kind"],
                                             e.get("info_type", ""), e.get("reason", "")))
    a("")
    return "\n".join(out)


def open_input(path):
    if path == "-":
        return sys.stdin
    if path.endswith(".gz"):
        return io.TextIOWrapper(gzip.open(path, "rb"), encoding="utf-8", errors="replace")
    return open(path, "r", encoding="utf-8", errors="replace")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Ledger data served to peers, from a postfiatd debug.log")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("parse", help="read a log (plain, .gz or -) and report")
    p.add_argument("log")
    p.add_argument("--name", help="input name to print in the report (default: the path)")
    p.add_argument("--json", help="write the full result as JSON")
    p.add_argument("--peers", help="write the per-peer table as CSV")
    p.add_argument("--report", help="write a Markdown report")
    args = ap.parse_args(argv)
    if args.cmd != "parse":
        ap.print_help()
        return 2
    fh = open_input(args.log)
    try:
        result = analyse(fh)
    finally:
        if fh is not sys.stdin:
            fh.close()
    name = args.name or args.log
    if args.json:
        with open(args.json, "w") as out:
            json.dump(result, out, indent=1, sort_keys=True)
            out.write("\n")
    if args.peers:
        write_peers_csv(result, args.peers)
    if args.report:
        with open(args.report, "w") as out:
            out.write(render_report(result, name))
    t = result["totals"]
    print("requests %d, node IDs asked %d, nodes returned %d, peers %d, failed %d, "
          "refused %d, malformed %d" % (t["requests"], t["asked"], t["returned"], t["peers"],
                                        result["failures"]["failed"], result["failures"]["refused"],
                                        result["lines"]["malformed"]))
    if result["lines"]["used"] == 0:
        print("no processLedgerRequest lines found (is the Protocol partition at info level?)",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
