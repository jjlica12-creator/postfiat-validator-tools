#!/usr/bin/env python3
"""Field guide and coverage checker for a validator's debug.log.

  logguide.py guide   [--types types.json]            print the guide (Markdown)
  logguide.py check   LOG [--types F] [--json OUT]     coverage report for a log
                      [--min-ledgers N] [--min-coverage PCT] [--top N]
  logguide.py excerpt LOG [--rounds N]                 masked lines of N rounds

LOG is a file path, or - for standard input. Read-only: the tool only reads
the log and writes its report. Python standard library only.

Exit codes of check: 0 PASS, 1 ATTENTION, 2 UNKNOWN, 3 usage or data error.
"""
import argparse
import collections
import hashlib
import json
import os
import re
import sys

TOOL_VERSION = "1.0.0"
HERE = os.path.dirname(os.path.abspath(__file__))
LINE_RE = re.compile(
    r"^(\d{4}-[A-Z][a-z]{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d+) UTC (\w+):([A-Z]{3}) (.*)$")
B58 = "1-9A-HJ-NP-Za-km-z"
MASKS = [
    (re.compile(r"\bn[%s]{40,}" % B58), "<KEY>"),
    (re.compile(r"\br[%s]{24,34}\b" % B58), "<ACCOUNT>"),
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b"), "<IP>"),
    (re.compile(r"\[[0-9A-Fa-f:]*:[0-9A-Fa-f:]*\]"), "<IP6>"),
]
HEX_RE = re.compile(r"[0-9A-Fa-f]{16,}")
NUM_RE = re.compile(r"\d+")
REQUIRED = ("id", "partition", "severity", "pattern", "example", "meaning",
            "source", "per_ledger", "cadence", "missing", "excess")


def mask(text):
    """Replace validator keys, account addresses and IP addresses."""
    for rx, repl in MASKS:
        text = rx.sub(repl, text)
    return text


def template(partition, severity, body):
    """Masked, number-free form of a line, used to group unknown lines."""
    body = mask(body)
    body = HEX_RE.sub("<H>", body)
    body = NUM_RE.sub("<N>", body)
    return "%s:%s %s" % (partition, severity, body[:160])


def load_types(path):
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    seen = set()
    for t in data["types"]:
        for key in REQUIRED:
            if key not in t:
                raise ValueError("type %r lacks %r" % (t.get("id"), key))
        if t["id"] in seen:
            raise ValueError("duplicate id %r" % t["id"])
        seen.add(t["id"])
        pl = t["per_ledger"]
        if pl is not None:
            if (not isinstance(pl, list) or len(pl) != 2
                    or not all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in pl)
                    or pl[0] > pl[1] or pl[0] < 0):
                raise ValueError("type %r: per_ledger must be [low, high] or null" % t["id"])
        t["_rx"] = re.compile(t["pattern"])
    marker = data["ledger_marker"]
    if marker not in seen:
        raise ValueError("ledger_marker %r is not a type id" % marker)
    return data


def classify(types, partition, severity, body):
    """Id of the documented type a line belongs to, or None."""
    for t in types:
        if t["partition"] == partition and t["severity"] == severity \
                and t["_rx"].match(body):
            return t["id"]
    return None


def open_log(path):
    if path == "-":
        return sys.stdin.buffer
    return open(path, "rb")


def grade(count, ledgers, per_ledger, min_ledgers):
    if per_ledger is None:
        return "NO_EXPECTATION", None
    if ledgers < min_ledgers or ledgers == 0:
        return "UNKNOWN", None
    rate = count / ledgers
    low, high = per_ledger
    if count == 0 and low > 0:
        return "ABSENT", rate
    if rate < low:
        return "LOW", rate
    if rate > high:
        return "HIGH", rate
    return "OK", rate


def check(log, data, min_ledgers, min_coverage, top):
    types = data["types"]
    marker = data["ledger_marker"]
    seq_rx = re.compile(r"(\d+)")
    counts = collections.OrderedDict((t["id"], 0) for t in types)
    by_sev = collections.Counter()
    unknown = collections.Counter()
    unknown_example = {}
    sha = hashlib.sha256()
    total = parsed = unparsed = matched = 0
    first_ts = last_ts = None
    seqs = set()
    for raw in log:
        sha.update(raw)
        total += 1
        line = raw.decode("utf-8", "replace").rstrip("\r\n")
        m = LINE_RE.match(line)
        if not m:
            unparsed += 1
            continue
        parsed += 1
        ts, partition, severity, body = m.groups()
        if first_ts is None:
            first_ts = ts
        last_ts = ts
        by_sev[severity] += 1
        tid = classify(types, partition, severity, body)
        if tid is None:
            key = template(partition, severity, body)
            unknown[key] += 1
            if key not in unknown_example:
                unknown_example[key] = mask(line)[:240]
            continue
        matched += 1
        counts[tid] += 1
        if tid == marker:
            sm = seq_rx.search(body)
            if sm:
                seqs.add(int(sm.group(1)))
    ledgers = counts[marker]
    undocumented = parsed - matched
    coverage = round(100.0 * matched / parsed, 4) if parsed else None
    rows = []
    not_ok = []
    any_unknown = False
    for t in types:
        g, rate = grade(counts[t["id"]], ledgers, t["per_ledger"], min_ledgers)
        if g in ("LOW", "HIGH", "ABSENT"):
            not_ok.append(t["id"])
        if g == "UNKNOWN":
            any_unknown = True
        rows.append({
            "id": t["id"], "partition": t["partition"], "severity": t["severity"],
            "count": counts[t["id"]],
            "per_ledger": None if rate is None else round(rate, 4),
            "expected_per_ledger": t["per_ledger"], "grade": g})
    coverage_ok = coverage is not None and coverage >= min_coverage
    if parsed == 0 or any_unknown:
        overall = "UNKNOWN"
    elif not_ok or not coverage_ok:
        overall = "ATTENTION"
    else:
        overall = "PASS"
    top_unknown = [
        {"count": c, "template": k, "example": unknown_example[k]}
        for k, c in sorted(unknown.items(), key=lambda kv: (-kv[1], kv[0]))[:top]]
    return {
        "tool_version": TOOL_VERSION,
        "guide_version": data["guide_version"],
        "input_sha256": sha.hexdigest(),
        "lines_total": total, "lines_parsed": parsed, "lines_unparsed": unparsed,
        "lines_matched": matched, "lines_undocumented": undocumented,
        "coverage_pct": coverage, "min_coverage_pct": min_coverage,
        "coverage_ok": coverage_ok,
        "first_timestamp": first_ts, "last_timestamp": last_ts,
        "ledgers": ledgers, "min_ledgers": min_ledgers,
        "ledger_seq_first": min(seqs) if seqs else None,
        "ledger_seq_last": max(seqs) if seqs else None,
        "ledger_seq_distinct": len(seqs),
        "by_severity": dict(sorted(by_sev.items())),
        "documented_types": len(types),
        "types_seen": sum(1 for r in rows if r["count"] > 0),
        "types": rows,
        "not_ok": not_ok,
        "undocumented_templates": len(unknown),
        "top_undocumented": top_unknown,
        "overall": overall,
    }


def report(res):
    out = []
    out.append("log field guide check  tool %s  guide %s" % (res["tool_version"], res["guide_version"]))
    out.append("input sha256 %s" % res["input_sha256"])
    out.append("window  %s UTC  ->  %s UTC" % (res["first_timestamp"], res["last_timestamp"]))
    out.append("lines   total=%d parsed=%d unparsed=%d" % (
        res["lines_total"], res["lines_parsed"], res["lines_unparsed"]))
    out.append("coverage  matched=%d undocumented=%d coverage_pct=%s (minimum %s) coverage_ok=%s" % (
        res["lines_matched"], res["lines_undocumented"], res["coverage_pct"],
        res["min_coverage_pct"], res["coverage_ok"]))
    out.append("ledgers  count=%d first=%s last=%s distinct=%d (minimum for rates %d)" % (
        res["ledgers"], res["ledger_seq_first"], res["ledger_seq_last"],
        res["ledger_seq_distinct"], res["min_ledgers"]))
    out.append("severity  " + " ".join("%s=%d" % kv for kv in res["by_severity"].items()))
    out.append("types  documented=%d seen=%d" % (res["documented_types"], res["types_seen"]))
    out.append("%-14s %-18s %8s %10s %-12s %s" % ("grade", "type", "count", "per_ledger", "expected", "partition:severity"))
    for r in res["types"]:
        exp = "-" if r["expected_per_ledger"] is None else "%s..%s" % tuple(r["expected_per_ledger"])
        rate = "-" if r["per_ledger"] is None else "%.4f" % r["per_ledger"]
        out.append("%-14s %-18s %8d %10s %-12s %s:%s" % (
            r["grade"], r["id"], r["count"], rate, exp, r["partition"], r["severity"]))
    out.append("undocumented templates=%d (top %d shown)" % (
        res["undocumented_templates"], len(res["top_undocumented"])))
    for u in res["top_undocumented"]:
        out.append("  %6d  %s" % (u["count"], u["template"]))
    out.append("not_ok=%s" % (",".join(res["not_ok"]) or "none"))
    out.append("OVERALL: %s" % res["overall"])
    return "\n".join(out) + "\n"


def guide(data):
    types = data["types"]
    o = []
    o.append("# Reading a validator's debug.log: a field guide")
    o.append("")
    o.append("Generated by `logguide.py guide` from `types.json` (guide version %s). Do not edit by hand." % data["guide_version"])
    o.append("")
    o.append(data["intro"])
    o.append("")
    o.append("## How a line is built")
    o.append("")
    o.append(data["line_format"])
    o.append("")
    o.append("## The lines of one round")
    o.append("")
    o.append("The regular lines come first, in the order they usually appear, starting where the node opens a round (validation and heartbeat lines are spread through the round). A round that opens with `Consensus time for #N` ends with `Advancing accepted ledger to N` and the close-time lines. The occasional types (range starting at 0) come last.")
    o.append("")
    o.append("| # | Line type | Partition:severity | Expected per validated ledger |")
    o.append("| --- | --- | --- | --- |")
    n = 0
    for t in types:
        if t["per_ledger"] is None:
            continue
        n += 1
        o.append("| %d | [`%s`](#%s) | %s:%s | %s to %s |" % (
            n, t["id"], t["id"], t["partition"], t["severity"], t["per_ledger"][0], t["per_ledger"][1]))
    o.append("")
    o.append("Lines that do not follow the ledger rhythm:")
    o.append("")
    for t in types:
        if t["per_ledger"] is None:
            o.append("- [`%s`](#%s) (%s:%s): %s" % (t["id"], t["id"], t["partition"], t["severity"], t["cadence"]))
    o.append("")
    o.append("## Every line type")
    for t in types:
        o.append("")
        o.append("### %s" % t["id"])
        o.append("")
        o.append("- Partition and severity: `%s:%s`" % (t["partition"], t["severity"]))
        o.append("- Example: `%s`" % t["example"])
        o.append("- Pattern: `%s`" % t["pattern"])
        o.append("- Meaning: %s" % t["meaning"])
        o.append("- How often: %s" % t["cadence"])
        if t["per_ledger"] is not None:
            o.append("- Checked range: %s to %s per validated ledger" % tuple(t["per_ledger"]))
        o.append("- If it is missing: %s" % t["missing"])
        o.append("- If there are far more: %s" % t["excess"])
        o.append("- Written by: %s" % t["source"])
    o.append("")
    o.append("## Notes")
    o.append("")
    for note in data["notes"]:
        o.append("- " + note)
    return "\n".join(o) + "\n"


def excerpt(log, data, rounds):
    """Masked lines from the first round start to the start of round N+1."""
    start_rx = re.compile(r"^Consensus time for #")
    out = []
    started = 0
    for raw in log:
        line = raw.decode("utf-8", "replace").rstrip("\r\n")
        m = LINE_RE.match(line)
        if m and m.group(2) == "NetworkOPs" and start_rx.match(m.group(4)):
            started += 1
            if started > rounds:
                break
        if started:
            out.append(mask(line))
    return "\n".join(out) + ("\n" if out else "")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    g = sub.add_parser("guide")
    g.add_argument("--types", default=os.path.join(HERE, "types.json"))
    c = sub.add_parser("check")
    c.add_argument("log")
    c.add_argument("--types", default=os.path.join(HERE, "types.json"))
    c.add_argument("--json", dest="json_out")
    c.add_argument("--min-ledgers", type=int, default=20)
    c.add_argument("--min-coverage", type=float, default=99.0)
    c.add_argument("--top", type=int, default=10)
    e = sub.add_parser("excerpt")
    e.add_argument("log")
    e.add_argument("--types", default=os.path.join(HERE, "types.json"))
    e.add_argument("--rounds", type=int, default=1)
    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 3
    try:
        data = load_types(args.types)
    except (OSError, ValueError, KeyError) as exc:
        sys.stderr.write("cannot load types file: %s\n" % exc)
        return 3
    if args.cmd == "guide":
        sys.stdout.write(guide(data))
        return 0
    try:
        log = open_log(args.log)
    except OSError as exc:
        sys.stderr.write("cannot read log: %s\n" % exc)
        return 3
    if args.cmd == "excerpt":
        sys.stdout.write(excerpt(log, data, args.rounds))
        return 0
    res = check(log, data, args.min_ledgers, args.min_coverage, args.top)
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(res, fh, indent=1, sort_keys=True)
            fh.write("\n")
    sys.stdout.write(report(res))
    return {"PASS": 0, "ATTENTION": 1, "UNKNOWN": 2}[res["overall"]]


if __name__ == "__main__":
    sys.exit(main())
