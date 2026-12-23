#!/usr/bin/env python3
"""logbudget.py - what fills a postfiatd debug.log, and what keeping it costs.

    python3 logbudget.py scan FILE --json result.json [--name LABEL]
    python3 logbudget.py report result.json [--rotation rotation.json] --report REPORT.md

scan    reads one log file once (plain, .gz, or - for stdin) and counts lines
        and bytes per partition, severity, message family and hour. It also
        checks the arithmetic of the transaction-database "Free pages / Free
        space" lines. The JSON it writes holds counts and normalised message
        text only: node keys, addresses, IP addresses, hashes and numbers are
        replaced by placeholders before anything is stored.
report  turns that JSON into a Markdown report. With --rotation it adds the
        measured gzip ratio, a retention table and the history window.

Python standard library only. Reads its input and writes only the files named
with --json and --report. It never contacts the node.
"""
import argparse
import calendar
import gzip
import hashlib
import json
import re
import sys

VERSION = "1.0"
MONTHS = {"Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
          "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12}
SEVERITIES = ("TRC", "DBG", "NFO", "WRN", "ERR", "FTL")
FAMILY_MAX = 80
MB512 = 512 * 1024 * 1024
UNKNOWN_SIZE = 2 ** 64 - 1  # what the node prints when it cannot stat the file

HEADER = re.compile(
    rb"^(\d{4})-([A-Z][a-z]{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})(?:\.(\d+))? UTC "
    rb"([^\s:]+):([A-Z]{3})(?: (.*))?$")

# Order matters: longer identifiers first, plain numbers last.
RE_URL = re.compile(r"\bhttps?://\S+")
RE_KEY = re.compile(r"\bn[1-9A-HJ-NP-Za-km-z]{40,}\b")
RE_ACCT = re.compile(r"\br[1-9A-HJ-NP-Za-km-z]{24,34}\b")
RE_IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b")
RE_HEX = re.compile(r"\b(?=[0-9]*[A-Fa-f])[0-9A-Fa-f]{8,}\b")
RE_B58 = re.compile(r"\b(?=[1-9]*[A-HJ-NP-Za-km-z])[1-9A-HJ-NP-Za-km-z]{30,}\b")
RE_NUM = re.compile(r"(?:(?<![^\s(=:,])-)?\d+(?:\.\d+)*")
RE_WS = re.compile(r"\s+")

RE_FREE = re.compile(
    r"^Transaction DB pathname: .*; file size: (\d+) bytes; "
    r"SQLite page size: (\d+) bytes; Free pages: (\d+); "
    r"Free space: (\d+) bytes; ")


def family_of(message):
    """Normalised, shortened form of one message (text, not bytes)."""
    s = RE_URL.sub("<URL>", message)
    s = RE_KEY.sub("<KEY>", s)
    s = RE_ACCT.sub("<ACCT>", s)
    s = RE_IP.sub("<IP>", s)
    s = RE_HEX.sub("<HEX>", s)
    s = RE_B58.sub("<BASE>", s)
    s = RE_NUM.sub("<N>", s)
    s = RE_WS.sub(" ", s).strip()
    if not s:
        return "(empty message)"
    if len(s) > FAMILY_MAX:
        return s[:FAMILY_MAX] + "..."
    return s


def classify(raw):
    """One raw line (bytes, with its line ending) -> None for a line that does
    not start a log entry, else a dict of its fields."""
    body = raw.rstrip(b"\r\n")
    m = HEADER.match(body)
    if not m:
        return None
    year, mon, day, hh, mm, ss = (m.group(i).decode("ascii") for i in range(1, 7))
    if mon not in MONTHS:
        return None
    if not (1 <= int(day) <= 31 and int(hh) <= 23 and int(mm) <= 59 and int(ss) <= 60):
        return None
    frac = m.group(7).decode("ascii") if m.group(7) else ""
    message = (m.group(10) or b"").decode("utf-8", "replace")
    stamp = "%s-%02d-%s %s:%s:%s" % (year, MONTHS[mon], day, hh, mm, ss)
    return {
        "stamp": stamp,
        "hour": stamp[:13],
        "frac": frac,
        "partition": m.group(8).decode("utf-8", "replace"),
        "severity": m.group(9).decode("ascii"),
        "message": message,
    }


def epoch(stamp):
    return calendar.timegm((int(stamp[0:4]), int(stamp[5:7]), int(stamp[8:10]),
                            int(stamp[11:13]), int(stamp[14:16]), int(stamp[17:19]), 0, 0, 0))


def epoch_ms(stamp, frac):
    return epoch(stamp) * 1000 + int((frac + "000")[:3])


def check_free(file_size, page_size, free_pages, free_space):
    """Arithmetic of one distinct set of values from the free-space line."""
    out = {"file_size": file_size, "page_size": page_size,
           "free_pages": free_pages, "free_space": free_space}
    out["file_size_known"] = file_size != UNKNOWN_SIZE
    out["product_matches"] = free_pages * page_size == free_space
    whole = out["file_size_known"] and page_size > 0 and file_size % page_size == 0
    out["pages_in_file"] = file_size // page_size if whole else None
    out["implied_max_page_count"] = free_pages + out["pages_in_file"] if whole else None
    out["free_space_below_512mb"] = free_space < MB512
    return out


def open_input(path):
    if path == "-":
        return sys.stdin.buffer
    f = open(path, "rb")
    magic = f.read(2)
    f.seek(0)
    if magic == b"\x1f\x8b":
        return gzip.GzipFile(fileobj=f)
    return f


def scan(stream, name):
    """Single pass over a binary stream. Returns the result dictionary."""
    sha = hashlib.sha256()
    cells = {}       # (hour, partition, severity, family) -> [entries, lines, bytes]
    total_lines = total_bytes = 0
    entries = 0
    orphan_lines = orphan_bytes = 0
    cont_lines = cont_bytes = 0
    blank_lines = 0
    crlf_lines = 0
    longest = 0
    unknown_sev = 0
    ends_with_newline = True
    first = last = None
    current = None
    free = {}        # (file_size, page_size, free_pages, free_space) -> count
    free_lines = free_unparsed = 0
    free_prev_ms = None
    free_gaps = {}   # whole seconds between consecutive lines -> count
    for raw in stream:
        sha.update(raw)
        n = len(raw)
        total_lines += 1
        total_bytes += n
        ends_with_newline = raw.endswith(b"\n")
        if raw.endswith(b"\r\n"):
            crlf_lines += 1
        if n > longest:
            longest = n
        if not raw.strip():
            blank_lines += 1
        f = classify(raw)
        if f is None:
            if current is None:
                orphan_lines += 1
                orphan_bytes += n
            else:
                cont_lines += 1
                cont_bytes += n
                current[1] += 1
                current[2] += n
            continue
        entries += 1
        if f["severity"] not in SEVERITIES:
            unknown_sev += 1
        key = (f["hour"], f["partition"], f["severity"], family_of(f["message"]))
        current = cells.get(key)
        if current is None:
            current = cells[key] = [0, 0, 0]
        current[0] += 1
        current[1] += 1
        current[2] += n
        if first is None or f["stamp"] < first:
            first = f["stamp"]
        if last is None or f["stamp"] > last:
            last = f["stamp"]
        if f["message"].startswith("Transaction DB pathname: "):
            free_lines += 1
            m = RE_FREE.match(f["message"])
            if not m:
                free_unparsed += 1
            else:
                t = tuple(int(x) for x in m.groups())
                free[t] = free.get(t, 0) + 1
            ms = epoch_ms(f["stamp"], f["frac"])
            if free_prev_ms is not None:
                gap = int(round((ms - free_prev_ms) / 1000.0))
                free_gaps[gap] = free_gaps.get(gap, 0) + 1
            free_prev_ms = ms
    span = epoch(last) - epoch(first) if first else 0
    rows = [{"hour": k[0], "partition": k[1], "severity": k[2], "family": k[3],
             "entries": v[0], "lines": v[1], "bytes": v[2]}
            for k, v in sorted(cells.items())]
    return {
        "tool": "logbudget.py " + VERSION,
        "input": {"name": name, "bytes": total_bytes, "lines": total_lines,
                  "sha256": sha.hexdigest(), "ends_with_newline": ends_with_newline},
        "totals": {
            "entries": entries,
            "continuation_lines": cont_lines, "continuation_bytes": cont_bytes,
            "orphan_lines": orphan_lines, "orphan_bytes": orphan_bytes,
            "blank_lines": blank_lines, "crlf_lines": crlf_lines,
            "unknown_severity_entries": unknown_sev,
            "longest_line_bytes": longest,
            "first": first, "last": last, "span_seconds": span,
        },
        "free_space_line": {
            "lines": free_lines, "unparsed": free_unparsed,
            "values": [dict(check_free(*t), lines=c) for t, c in sorted(free.items())],
            "gap_seconds": {str(k): v for k, v in sorted(free_gaps.items())},
        },
        "rows": rows,
    }


# ---------------------------------------------------------------- report ----

def pct(part, whole):
    return round(100.0 * part / whole, 2) if whole else None


def group(rows, fields):
    """Sum entries, lines and bytes over rows by the given field names.
    Sorted by bytes (largest first), then by key."""
    acc = {}
    for r in rows:
        k = tuple(r[f] for f in fields)
        a = acc.setdefault(k, [0, 0, 0])
        a[0] += r["entries"]
        a[1] += r["lines"]
        a[2] += r["bytes"]
    return sorted(acc.items(), key=lambda kv: (-kv[1][2], kv[0]))


def per_day(amount, span_seconds):
    return amount * 86400.0 / span_seconds if span_seconds else None


def rotation_figures(rot):
    """Figures from a rotation description (see README): gzip ratio and window."""
    comp = [f for f in rot["files"] if f.get("compressed")]
    stored = sum(f["stored_bytes"] for f in comp)
    raw = sum(f["raw_bytes"] for f in comp)
    ratios = [f["stored_bytes"] / f["raw_bytes"] for f in comp if f["raw_bytes"]]
    out = {
        "compressed_files": len(comp),
        "stored_bytes": stored, "raw_bytes": raw,
        "ratio": stored / raw if raw else None,
        "ratio_min": min(ratios) if ratios else None,
        "ratio_max": max(ratios) if ratios else None,
        "on_disk_bytes": sum(f["stored_bytes"] for f in rot["files"]),
        "files": len(rot["files"]),
    }
    if rot.get("oldest_first_entry") and rot.get("listing_time"):
        out["history_hours"] = (epoch(rot["listing_time"]) - epoch(rot["oldest_first_entry"])) / 3600.0
    else:
        out["history_hours"] = None
    return out


def retention(bytes_per_day, ratio, days):
    return [{"days": d, "raw_bytes": bytes_per_day * d,
             "gzip_bytes": bytes_per_day * d * ratio if ratio is not None else None}
            for d in days]


def p2(part, whole):
    v = pct(part, whole)
    return "n/a" if v is None else "%.2f" % v


def mb(n):
    return "%.1f" % (n / 1e6)


def gb(n):
    return "%.2f" % (n / 1e9)


def size(n):
    """Human size for the budget table: GB from 1 GB up, else whole MB."""
    return ("%s GB" % gb(n)) if n >= 1e9 else ("%.0f MB" % (n / 1e6))


def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "|".join(" --- " for _ in head) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(c) for c in r) + " |")
    return out


def md_escape(s):
    return s.replace("|", "\\|").replace("`", "'")


def make_report(res, rot, top, days):
    inp, tot, rows = res["input"], res["totals"], res["rows"]
    B, L, span = inp["bytes"], inp["lines"], tot["span_seconds"]
    o = ["# Log volume and retention budget", ""]
    o += ["Made by `%s` from `%s`." % (res["tool"], inp["name"]), ""]
    o += ["## Input", ""]
    o += table(["Item", "Value"], [
        ["File", "`%s`" % inp["name"]],
        ["Size", "%d bytes (%s MB)" % (B, mb(B))],
        ["Lines", L],
        ["SHA-256", "`%s`" % inp["sha256"]],
        ["First entry", "%s UTC" % tot["first"]],
        ["Last entry", "%s UTC" % tot["last"]],
        ["Span", "%d s (%.2f h)" % (span, span / 3600.0)],
        ["Log entries", tot["entries"]],
        ["Continuation lines", "%d (%d bytes)" % (tot["continuation_lines"], tot["continuation_bytes"])],
        ["Lines before the first entry", "%d (%d bytes)" % (tot["orphan_lines"], tot["orphan_bytes"])],
        ["Blank lines", tot["blank_lines"]],
        ["Entries with an unknown severity code", tot["unknown_severity_entries"]],
        ["Longest line", "%d bytes" % tot["longest_line_bytes"]],
    ])
    counted = sum(r["bytes"] for r in rows) + tot["orphan_bytes"]
    counted_l = sum(r["lines"] for r in rows) + tot["orphan_lines"]
    o += ["", "Every byte is counted once: the tables below add up to %d bytes and %d lines (%s)." % (
        counted, counted_l, "equal to the file" if (counted, counted_l) == (B, L) else "NOT equal to the file"), ""]
    if span:
        o += ["## Rate", ""]
        o += table(["Per", "Lines", "Bytes"], [
            ["second", "%.1f" % (L / span), "%.0f" % (B / span)],
            ["hour", "%.0f" % (L * 3600.0 / span), "%s MB" % mb(B * 3600.0 / span)],
            ["day", "%.0f" % per_day(L, span), "%s MB" % mb(per_day(B, span))],
        ])
        o += [""]
    o += ["## By partition", ""]
    o += table(["Partition", "Entries", "Lines", "Bytes", "% of bytes", "Bytes per entry"],
               [[k[0], v[0], v[1], v[2], p2(v[2], B), "%.0f" % (v[2] / v[0])]
                for k, v in group(rows, ["partition"])])
    o += ["", "## By severity", ""]
    o += table(["Severity", "Entries", "Lines", "Bytes", "% of bytes"],
               [[k[0], v[0], v[1], v[2], p2(v[2], B)] for k, v in group(rows, ["severity"])])
    fams = group(rows, ["partition", "severity", "family"])
    o += ["", "## Top message families", "",
          "%d families in all; the %d largest by bytes. Placeholders: `<N>` number, `<HEX>` hex string, "
          "`<KEY>` node key, `<ACCT>` account, `<IP>` address, `<URL>` link, `<BASE>` other long base58 text."
          % (len(fams), min(top, len(fams))), ""]
    cum = 0
    trs = []
    for k, v in fams[:top]:
        cum += v[2]
        trs.append([k[0], k[1], "`%s`" % md_escape(k[2]), v[0], v[2], p2(v[2], B), p2(cum, B)])
    o += table(["Partition", "Sev", "Family", "Entries", "Bytes", "% of bytes", "Running %"], trs)
    o += ["", "## By hour", ""]
    hours = sorted(group(rows, ["hour"]), key=lambda kv: kv[0])
    o += table(["Hour (UTC)", "Entries", "Lines", "Bytes"], [[k[0], v[0], v[1], v[2]] for k, v in hours])
    fs = res["free_space_line"]
    o += ["", "## Transaction-database free-space line", "",
          "%d lines, %d not in the expected form. Distinct value sets:" % (fs["lines"], fs["unparsed"]), ""]
    o += table(["Lines", "File size", "Page size", "Free pages", "Free space", "pages x size = space",
                "Pages in file", "Implied max_page_count", "Below 512 MB"],
               [[v["lines"], v["file_size"] if v["file_size_known"] else "unknown", v["page_size"],
                 v["free_pages"], v["free_space"], "yes" if v["product_matches"] else "NO",
                 v["pages_in_file"], v["implied_max_page_count"],
                 "YES" if v["free_space_below_512mb"] else "no"] for v in fs["values"]])
    if fs["gap_seconds"]:
        o += ["", "Seconds between consecutive lines (rounded): " +
              ", ".join("%s s x %d" % (k, v) for k, v in fs["gap_seconds"].items()) + "."]
    if rot is not None and span:
        rf = rotation_figures(rot)
        bpd = per_day(B, span)
        o += ["", "## Compression measured on the rotated files", ""]
        o += table(["File", "On disk (bytes)", "Uncompressed (bytes)", "Ratio"],
                   [[("`%s`" % f["name"]), f["stored_bytes"], f.get("raw_bytes", ""),
                     ("%.4f" % (f["stored_bytes"] / f["raw_bytes"])) if f.get("compressed") else "not compressed"]
                    for f in rot["files"]])
        if rf["ratio"] is not None:
            o += ["", "Compressed files together: %d / %d = **%.4f** (%.1f to 1); single files %.4f to %.4f." % (
                rf["stored_bytes"], rf["raw_bytes"], rf["ratio"], 1 / rf["ratio"], rf["ratio_min"], rf["ratio_max"])]
        o += ["", "## Retention budget", "",
              "Rate used: %d bytes x 86400 / %d s = %.0f bytes per day (%s MB)." % (B, span, bpd, mb(bpd)), ""]
        o += table(["Days kept", "Raw", "Gzip-compressed"],
                   [[r["days"], size(r["raw_bytes"]),
                     size(r["gzip_bytes"]) if r["gzip_bytes"] is not None else "n/a"]
                    for r in retention(bpd, rf["ratio"], days)])
        o += ["", "## History kept now", ""]
        o += table(["Item", "Value"], [
            ["Log files listed", rf["files"]],
            ["Bytes on disk", "%d (%s MB)" % (rf["on_disk_bytes"], mb(rf["on_disk_bytes"]))],
            ["Listing taken", "%s UTC" % rot.get("listing_time")],
            ["First entry of the oldest file", "%s UTC" % rot.get("oldest_first_entry")],
            ["History available", ("%.1f hours" % rf["history_hours"]) if rf["history_hours"] is not None else "n/a"],
        ])
    return "\n".join(o) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("file")
    s.add_argument("--name")
    s.add_argument("--json", required=True)
    r = sub.add_parser("report")
    r.add_argument("result")
    r.add_argument("--rotation")
    r.add_argument("--report", required=True)
    r.add_argument("--top", type=int, default=25)
    r.add_argument("--days", default="2,7,14,30")
    a = ap.parse_args(argv)
    if a.cmd == "scan":
        stream = open_input(a.file)
        res = scan(stream, a.name or a.file.rsplit("/", 1)[-1])
        with open(a.json, "w") as f:
            json.dump(res, f, indent=1, sort_keys=True)
            f.write("\n")
        t = res["totals"]
        print("lines %d, bytes %d, entries %d, continuation %d, before first entry %d, families %d, sha256 %s" % (
            res["input"]["lines"], res["input"]["bytes"], t["entries"], t["continuation_lines"],
            t["orphan_lines"], len({(x["partition"], x["severity"], x["family"]) for x in res["rows"]}),
            res["input"]["sha256"]))
        return 0
    with open(a.result) as f:
        res = json.load(f)
    rot = None
    if a.rotation:
        with open(a.rotation) as f:
            rot = json.load(f)
    days = [int(x) for x in a.days.split(",") if x.strip()]
    with open(a.report, "w") as f:
        f.write(make_report(res, rot, a.top, days))
    return 0


if __name__ == "__main__":
    sys.exit(main())
