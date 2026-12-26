#!/usr/bin/env python3
"""countsgrowth.py - compare saved answers of the admin RPC get_counts.

  python3 countsgrowth.py [options] FILE [FILE ...]

FILE is one of
  *.json   one answer exactly as the node gave it ({"result": {...}}), or one
           wrapper object {"taken_utc": ..., "process_kB": {...}, "response": {...}}
  *.jsonl  one wrapper object per line, as host-series.sh writes them; a line
           {"meta": {"started_at": ...}} gives the container start time

Snapshots are put in order of the node's own `uptime`.  The first snapshot is
compared with all later ones.  Per counter the tool prints: first, the lowest
and highest later value, last, change (last - first), change per day and a
status:
  growing     first is below the whole later range by more than the threshold
  shrinking   first is above the whole later range by more than the threshold
  flat        anything else
  incomplete  the counter is not listed in the first or in the last snapshot
The threshold is --flat-pct percent (default 5) of the largest of |first|,
|lowest later|, |highest later|, and at least --flat-abs (default 0).

Options
  --flat-pct P     see above (default 5)
  --flat-abs A     see above (default 0)
  --csv FILE       write the counter table as CSV
  --sysstat FILE   also summarise memory history written by host-sysstat.sh
  --report FILE    write a Markdown report
  --source TEXT    a line for the report saying where the input came from (repeatable)
  --section FILE   append this Markdown file to the report (repeatable)

Standard library only.  Reads its input files, writes only the files named by
--csv and --report.  Exit 0 = compared, 2 = bad input or usage, 3 = the
snapshots are not all from one process run.
"""
import csv
import datetime
import decimal
import hashlib
import json
import re
import sys
from fractions import Fraction

UNIT_SECONDS = {"year": 365 * 86400, "day": 86400, "hour": 3600, "minute": 60, "second": 1}
UNIT_ORDER = ["year", "day", "hour", "minute", "second"]
SAME_RUN_TOLERANCE_S = 120
MEMORY_FIELDS = ["VmSize", "VmHWM", "VmRSS", "RssAnon", "RssFile", "VmData", "VmSwap"]
KIND_ORDER = ["object", "event", "cache size", "SQLite memory", "node store total",
              "gauge", "setting", "other"]
KIND_TEXT = {
    "object": "live instances of a counted class (goes up and down)",
    "event": "tally of events since start (only goes up)",
    "cache size": "entries in a cache or queue right now",
    "SQLite memory": "kilobytes of memory SQLite has in use (not file sizes)",
    "node store total": "node store total since start (only goes up)",
    "gauge": "rate or ratio right now",
    "setting": "thread counts and settings",
    "other": "not classified by this tool",
}
EVENT_NAMES = {"CachedView::hit", "CachedView::hitExpired", "CachedView::miss"}
CACHE_NAMES = {"AL_size", "fullbelow_size", "treenode_cache_size", "treenode_track_size",
               "local_txs", "read_queue"}
DB_NAMES = {"dbKBTotal", "dbKBLedger", "dbKBTransaction"}
STORE_NAMES = {"node_writes", "node_reads_total", "node_reads_hit", "node_written_bytes",
               "node_read_bytes", "node_reads_duration_us"}
GAUGE_NAMES = {"AL_hit_rate", "SLE_hit_rate", "ledger_hit_rate", "historical_perminute",
               "write_load"}
SETTING_NAMES = {"read_threads_total", "read_threads_running", "read_request_bundle"}
OBJECT_TOTAL = "(all counted classes together)"
RESIDENT_PLUS_SWAP = "VmRSS+VmSwap"


class InputError(Exception):
    pass


def kind_of(name):
    if name in EVENT_NAMES:
        return "event"
    if "::" in name:
        return "object"
    if name in CACHE_NAMES:
        return "cache size"
    if name in DB_NAMES:
        return "SQLite memory"
    if name in STORE_NAMES:
        return "node store total"
    if name in GAUGE_NAMES:
        return "gauge"
    if name in SETTING_NAMES:
        return "setting"
    return "other"


def parse_uptime(text):
    """'22 days, 21 hours, 55 minutes, 15 seconds' -> seconds.  The node leaves
    out a unit whose value is 0 and writes the singular for 1."""
    if not isinstance(text, str) or not text.strip():
        raise InputError("uptime is missing or empty")
    total = 0
    last_rank = -1
    for part in text.split(","):
        m = re.fullmatch(r"\s*(\d+) (year|day|hour|minute|second)(s?)\s*", part)
        if not m:
            raise InputError("uptime part not understood: %r" % part.strip())
        n, unit, plural = int(m.group(1)), m.group(2), m.group(3)
        rank = UNIT_ORDER.index(unit)
        if rank <= last_rank:
            raise InputError("uptime units out of order or repeated: %r" % text)
        if n == 0 or (n == 1) == bool(plural):
            raise InputError("uptime part not as the node writes it: %r" % part.strip())
        last_rank = rank
        total += n * UNIT_SECONDS[unit]
    return total


def parse_time(text):
    """'2026-12-26T16:30:05Z' or with fractional seconds -> whole epoch seconds (UTC)."""
    m = re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)(\.\d+)?Z", text or "")
    if not m:
        raise InputError("time not understood (want YYYY-MM-DDTHH:MM:SSZ): %r" % (text,))
    y, mo, d, h, mi, s = (int(x) for x in m.groups()[:6])
    try:
        dt = datetime.datetime(y, mo, d, h, mi, s, tzinfo=datetime.timezone.utc)
    except ValueError as e:
        raise InputError("time not valid: %r (%s)" % (text, e))
    return int(dt.timestamp())


def fmt_time(epoch):
    return datetime.datetime.fromtimestamp(epoch, datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def to_number(v):
    """int, Decimal, or a string holding an integer -> Fraction; else None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return Fraction(v)
    if isinstance(v, decimal.Decimal):
        return Fraction(v) if v.is_finite() else None
    if isinstance(v, str) and re.fullmatch(r"-?\d+", v):
        return Fraction(int(v))
    return None


def fmt(x, places=1):
    """Fraction -> text, rounded half away from zero; whole numbers without decimals."""
    if x is None:
        return "-"
    if x.denominator == 1:
        return str(x.numerator)
    scale = 10 ** places
    scaled = abs(x) * scale
    n = (scaled.numerator * 2 + scaled.denominator) // (scaled.denominator * 2)
    sign = "-" if x < 0 and n != 0 else ""
    if places == 0:
        return "%s%d" % (sign, n)
    return "%s%d.%0*d" % (sign, n // scale, places, n % scale)


def loads(text):
    return json.loads(text, parse_float=decimal.Decimal)


def snapshot_from(obj, origin):
    """One wrapper or raw answer -> snapshot dict, or raise InputError."""
    taken = None
    memory = {}
    if isinstance(obj, dict) and "response" in obj:
        if obj.get("taken_utc") is not None:
            taken = parse_time(obj["taken_utc"])
        for k, v in (obj.get("process_kB") or {}).items():
            n = to_number(v)
            if k in MEMORY_FIELDS and n is not None:
                memory[k] = n
        obj = obj["response"]
    if not isinstance(obj, dict) or not isinstance(obj.get("result"), dict):
        raise InputError("no answer (the node gave nothing or not an object)")
    result = obj["result"]
    if result.get("status") != "success":
        raise InputError("answer status is %r, not success" % (result.get("status"),))
    uptime = parse_uptime(result.get("uptime"))
    counters = {}
    for k, v in result.items():
        n = to_number(v)
        if n is not None:
            counters[k] = n
    if "VmRSS" in memory and "VmSwap" in memory:
        memory[RESIDENT_PLUS_SWAP] = memory["VmRSS"] + memory["VmSwap"]
    return {"origin": origin, "uptime": uptime, "taken": taken,
            "counters": counters, "memory": memory}


def read_inputs(paths):
    """-> (snapshots sorted by uptime, skipped [(origin, reason)], started_at or None, files)"""
    snaps, skipped, started, files = [], [], None, []
    for path in paths:
        try:
            with open(path, "rb") as f:
                raw = f.read()
        except OSError as e:
            raise InputError("cannot read %s: %s" % (path, e))
        files.append((path, hashlib.sha256(raw).hexdigest(), len(raw)))
        text = raw.decode("utf-8", "replace")
        if path.endswith(".jsonl"):
            items = [(i + 1, line) for i, line in enumerate(text.splitlines()) if line.strip()]
        else:
            items = [(None, text)]
        for lineno, chunk in items:
            origin = path if lineno is None else "%s:%d" % (path, lineno)
            try:
                obj = loads(chunk)
            except ValueError:
                skipped.append((origin, "not JSON"))
                continue
            if isinstance(obj, dict) and "meta" in obj and "response" not in obj:
                meta = obj["meta"] if isinstance(obj["meta"], dict) else {}
                if meta.get("started_at"):
                    try:
                        t = parse_time(meta["started_at"])
                    except InputError as e:
                        skipped.append((origin, str(e)))
                        continue
                    if started is not None and abs(started - t) > SAME_RUN_TOLERANCE_S:
                        raise RunError("two different container start times in the input")
                    started = t
                continue
            try:
                snaps.append(snapshot_from(obj, origin))
            except InputError as e:
                skipped.append((origin, str(e)))
    snaps.sort(key=lambda s: s["uptime"])
    return snaps, skipped, started, files


class RunError(Exception):
    pass


def check_same_run(snaps, started):
    """Every snapshot with a time must imply the same process start (taken - uptime),
    within SAME_RUN_TOLERANCE_S of each other and of the container start if known.
    Uptime must differ between snapshots.  -> list of text lines for the report."""
    lines = []
    for a, b in zip(snaps, snaps[1:]):
        if a["uptime"] == b["uptime"]:
            raise RunError("two snapshots have the same uptime (%s and %s)"
                           % (a["origin"], b["origin"]))
    starts = [(s["taken"] - s["uptime"], s["origin"]) for s in snaps if s["taken"] is not None]
    ref = started if started is not None else (starts[0][0] if starts else None)
    for t, origin in starts:
        if abs(t - ref) > SAME_RUN_TOLERANCE_S:
            raise RunError("%s implies a process start at %s, more than %d s from %s"
                           % (origin, fmt_time(t), SAME_RUN_TOLERANCE_S, fmt_time(ref)))
    if started is not None:
        lines.append("Container start time given by the input: %s." % fmt_time(started))
    if starts:
        lo, hi = min(t for t, _ in starts), max(t for t, _ in starts)
        lines.append("%d of %d snapshots carry the time they were taken; time minus uptime "
                     "gives a process start between %s and %s (allowed spread %d s)."
                     % (len(starts), len(snaps), fmt_time(lo), fmt_time(hi),
                        SAME_RUN_TOLERANCE_S))
    untimed = [s for s in snaps if s["taken"] is None]
    for s in untimed:
        if ref is not None:
            lines.append("%s carries no time; its uptime puts it at %s if it is from the "
                         "same run (not checked by the tool)."
                         % (s["origin"], fmt_time(ref + s["uptime"])))
        else:
            lines.append("%s carries no time; same run not checked." % s["origin"])
    return lines


def compare(series, span_s, flat_pct, flat_abs):
    """series: list of Fraction or None, one per snapshot, in uptime order.
    -> dict(first, lo, hi, last, change, per_day, status, listed)"""
    listed = sum(1 for v in series if v is not None)
    first, last = series[0], series[-1]
    later = [v for v in series[1:] if v is not None]
    lo = min(later) if later else None
    hi = max(later) if later else None
    row = {"first": first, "lo": lo, "hi": hi, "last": last, "listed": listed,
           "change": None, "per_day": None}
    if first is None or last is None:
        row["status"] = "incomplete"
        return row
    row["change"] = last - first
    row["per_day"] = row["change"] * 86400 / span_s
    thr = max(Fraction(flat_abs), Fraction(flat_pct) / 100 * max(abs(first), abs(lo), abs(hi)))
    if first < lo - thr:
        row["status"] = "growing"
    elif first > hi + thr:
        row["status"] = "shrinking"
    else:
        row["status"] = "flat"
    return row


def build_rows(snaps, flat_pct, flat_abs):
    span = snaps[-1]["uptime"] - snaps[0]["uptime"]
    names = sorted({k for s in snaps for k in s["counters"]})
    rows = []
    for name in names:
        r = compare([s["counters"].get(name) for s in snaps], span, flat_pct, flat_abs)
        r["name"], r["kind"] = name, kind_of(name)
        rows.append(r)
    totals = []
    for s in snaps:
        objs = [v for k, v in s["counters"].items() if kind_of(k) == "object"]
        totals.append(sum(objs, Fraction(0)) if objs else None)
    if any(t is not None for t in totals):
        r = compare(totals, span, flat_pct, flat_abs)
        r["name"], r["kind"] = OBJECT_TOTAL, "object"
        rows.append(r)
    rows.sort(key=lambda r: (KIND_ORDER.index(r["kind"]), r["name"] == OBJECT_TOTAL, r["name"]))
    return rows


def build_memory_rows(snaps, flat_pct, flat_abs):
    """Rows for the process memory fields, over the snapshots that carry them."""
    with_mem = [s for s in snaps if s["memory"]]
    if len(with_mem) < 2:
        return [], with_mem
    span = with_mem[-1]["uptime"] - with_mem[0]["uptime"]
    rows = []
    for name in MEMORY_FIELDS + [RESIDENT_PLUS_SWAP]:
        series = [s["memory"].get(name) for s in with_mem]
        if all(v is None for v in series):
            continue
        r = compare(series, span, flat_pct, flat_abs)
        r["name"], r["kind"] = name, "process memory (kB)"
        rows.append(r)
    return rows, with_mem


def read_sysstat(path):
    """host-sysstat.sh output -> per UTC day: samples and mean of kbcommit, kbmemused,
    kbavail (memory blocks) and kbswpused (swap blocks).  -> (days, unread_lines)"""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError as e:
        raise InputError("cannot read %s: %s" % (path, e))
    wanted = {"memory": ["kbcommit", "kbmemused", "kbavail"], "swap": ["kbswpused"]}
    days, block, cols, unread = {}, None, None, 0
    for line in lines:
        if line.startswith("== "):
            parts = line.split()
            block = parts[2] if len(parts) == 3 and parts[2] in wanted else None
            cols = None
            continue
        if not line.strip():
            continue
        f = line.split(";")
        if f[0] == "interval":
            cols = f
            continue
        m = re.fullmatch(r"(\d{4}-\d\d-\d\d) \d\d:\d\d:\d\d UTC", f[1]) if len(f) > 1 else None
        if block is None or cols is None or m is None or len(f) != len(cols):
            unread += 1
            continue
        day = days.setdefault(m.group(1), {})
        try:
            vals = {c: Fraction(decimal.Decimal(f[cols.index(c)])) for c in wanted[block]
                    if c in cols}
        except (decimal.InvalidOperation, ValueError):
            unread += 1
            continue
        for c, v in vals.items():
            tot = day.setdefault(c, [0, Fraction(0)])
            tot[0] += 1
            tot[1] += v
    out = []
    for d in sorted(days):
        row = {"day": d}
        for c in ["kbcommit", "kbmemused", "kbavail", "kbswpused"]:
            n, tot = days[d].get(c, [0, Fraction(0)])
            row[c + "_n"] = n
            row[c] = tot / n if n else None
        out.append(row)
    return out, unread


def sysstat_change(days, col):
    """Change of the day mean from the first to the last day with a full set of samples
    (at least 140 of the 144 ten-minute samples), in kB and kB per day."""
    full = [d for d in days if d[col + "_n"] >= 140]
    if len(full) < 2:
        return None
    a, b = full[0], full[-1]
    n_days = (datetime.date.fromisoformat(b["day"]) - datetime.date.fromisoformat(a["day"])).days
    change = b[col] - a[col]
    return {"from": a["day"], "to": b["day"], "days": n_days, "change": change,
            "per_day": change / n_days}


TABLE_HEAD = ["counter", "kind", "listed", "first", "later low", "later high", "last",
              "change", "per day", "status"]


def table_cells(r, n):
    p = 4 if r["kind"] == "gauge" else 1
    return [r["name"], r["kind"], "%d/%d" % (r["listed"], n), fmt(r["first"], p), fmt(r["lo"], p),
            fmt(r["hi"], p), fmt(r["last"], p), fmt(r["change"], p), fmt(r["per_day"], p),
            r["status"]]


def text_table(rows, n):
    cells = [TABLE_HEAD] + [table_cells(r, n) for r in rows]
    widths = [max(len(c[i]) for c in cells) for i in range(len(TABLE_HEAD))]
    out = []
    for c in cells:
        out.append("  ".join(c[i].ljust(widths[i]) if i < 2 or i == 9 else c[i].rjust(widths[i])
                             for i in range(len(c))).rstrip())
    return out


def md_table(rows, n):
    out = ["| " + " | ".join(TABLE_HEAD) + " |",
           "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |"]
    for r in rows:
        c = table_cells(r, n)
        c[0] = "`%s`" % c[0]
        out.append("| " + " | ".join(c) + " |")
    return out


def status_counts(rows):
    out = {}
    for r in rows:
        if r["name"] == OBJECT_TOTAL:
            continue
        key = (r["kind"], r["status"])
        out[key] = out.get(key, 0) + 1
    return out


def summary_lines(snaps, skipped, rows):
    span = snaps[-1]["uptime"] - snaps[0]["uptime"]
    out = ["snapshots compared: %d (skipped: %d)" % (len(snaps), len(skipped)),
           "uptime of first: %d s, of last: %d s, span: %d s = %s days"
           % (snaps[0]["uptime"], snaps[-1]["uptime"], span, fmt(Fraction(span, 86400), 3))]
    sc = status_counts(rows)
    for kind in KIND_ORDER:
        parts = ["%s %d" % (st, sc[(kind, st)])
                 for st in ["growing", "shrinking", "flat", "incomplete"] if (kind, st) in sc]
        if parts:
            out.append("%s: %s" % (kind, ", ".join(parts)))
    return out


def write_report(path, args, snaps, skipped, files, run_lines, rows, mem_rows, mem_snaps,
                 sysdays, sys_unread):
    n = len(snaps)
    L = ["# get_counts comparison", ""]
    L.append("Written by `countsgrowth.py`. The first snapshot (lowest uptime) is compared with "
             "all later ones. Threshold for flat: %s %% of the largest value, at least %s."
             % (args["flat_pct"], args["flat_abs"]))
    L.append("")
    L.append("## Input")
    L.append("")
    for s in args["sources"]:
        L.append("- " + s)
    L.append("")
    L.append("| file | bytes | SHA-256 |")
    L.append("| --- | ---: | --- |")
    for p, h, size in files:
        L.append("| `%s` | %d | `%s` |" % (p, size, h))
    L.append("")
    for line in summary_lines(snaps, skipped, rows):
        L.append("- " + line)
    for origin, reason in skipped:
        L.append("- skipped `%s`: %s" % (origin, reason))
    L.append("")
    L.append("## One process run?")
    L.append("")
    for line in run_lines:
        L.append("- " + line)
    L.append("")
    L.append("## Counters")
    L.append("")
    for kind in KIND_ORDER:
        sel = [r for r in rows if r["kind"] == kind]
        if not sel:
            continue
        L.append("### %s: %s" % (kind, KIND_TEXT[kind]))
        L.append("")
        L.extend(md_table(sel, n))
        L.append("")
    if mem_rows:
        L.append("## Process memory in the snapshots that carry it")
        L.append("")
        span = mem_snaps[-1]["uptime"] - mem_snaps[0]["uptime"]
        L.append("%d snapshots over %d s. Values in kB from /proc/PID/status. A per-day figure "
                 "from a span this short is an extrapolation." % (len(mem_snaps), span))
        L.append("")
        L.extend(md_table(mem_rows, len(mem_snaps)))
        L.append("")
    if sysdays is not None:
        L.append("## Host memory history (sysstat)")
        L.append("")
        L.append("Day means in kB, UTC days; n = ten-minute samples in the day. "
                 "Lines not understood: %d." % sys_unread)
        L.append("")
        L.append("| day | n | kbcommit | kbmemused | kbavail | swap n | kbswpused |")
        L.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: |")
        for d in sysdays:
            L.append("| %s | %d | %s | %s | %s | %d | %s |"
                     % (d["day"], d["kbcommit_n"], fmt(d["kbcommit"], 0), fmt(d["kbmemused"], 0),
                        fmt(d["kbavail"], 0), d["kbswpused_n"], fmt(d["kbswpused"], 0)))
        L.append("")
        for col in ["kbcommit", "kbswpused", "kbmemused"]:
            c = sysstat_change(sysdays, col)
            if c:
                L.append("- `%s`, first to last full day (%s to %s, %d days): %s kB, %s kB per day"
                         % (col, c["from"], c["to"], c["days"], fmt(c["change"], 0),
                            fmt(c["per_day"], 0)))
        L.append("")
    for sec in args["sections"]:
        with open(sec, encoding="utf-8") as f:
            L.append(f.read().rstrip("\n"))
        L.append("")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L).rstrip("\n") + "\n")


def parse_args(argv):
    args = {"flat_pct": "5", "flat_abs": "0", "csv": None, "sysstat": None, "report": None,
            "sources": [], "sections": [], "files": []}
    takes = {"--flat-pct": "flat_pct", "--flat-abs": "flat_abs", "--csv": "csv",
             "--sysstat": "sysstat", "--report": "report"}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in takes or a in ("--source", "--section"):
            if i + 1 >= len(argv):
                raise InputError("%s needs a value" % a)
            v = argv[i + 1]
            if a == "--source":
                args["sources"].append(v)
            elif a == "--section":
                args["sections"].append(v)
            else:
                args[takes[a]] = v
            i += 2
        elif a.startswith("--"):
            raise InputError("unknown option %s" % a)
        else:
            args["files"].append(a)
            i += 1
    for key in ("flat_pct", "flat_abs"):
        try:
            if Fraction(decimal.Decimal(args[key])) < 0:
                raise ValueError
        except (decimal.InvalidOperation, ValueError):
            raise InputError("--%s must be a number, 0 or more" % key.replace("_", "-"))
    if not args["files"]:
        raise InputError("no input files")
    return args


def main(argv):
    try:
        args = parse_args(argv)
        flat_pct = Fraction(decimal.Decimal(args["flat_pct"]))
        flat_abs = Fraction(decimal.Decimal(args["flat_abs"]))
        snaps, skipped, started, files = read_inputs(args["files"])
        if len(snaps) < 2:
            raise InputError("need at least 2 readable snapshots, have %d" % len(snaps))
        run_lines = check_same_run(snaps, started)
        rows = build_rows(snaps, flat_pct, flat_abs)
        mem_rows, mem_snaps = build_memory_rows(snaps, flat_pct, flat_abs)
        sysdays, sys_unread = (None, 0)
        if args["sysstat"]:
            sysdays, sys_unread = read_sysstat(args["sysstat"])
    except InputError as e:
        sys.stderr.write("countsgrowth: %s\n" % e)
        return 2
    except RunError as e:
        sys.stderr.write("countsgrowth: not one process run: %s\n" % e)
        return 3
    for line in summary_lines(snaps, skipped, rows):
        print(line)
    for origin, reason in skipped:
        print("skipped %s: %s" % (origin, reason))
    for line in run_lines:
        print(line)
    print()
    for line in text_table(rows, len(snaps)):
        print(line)
    if mem_rows:
        print()
        for line in text_table(mem_rows, len(mem_snaps)):
            print(line)
    if sysdays is not None:
        print()
        for col in ["kbcommit", "kbswpused", "kbmemused"]:
            c = sysstat_change(sysdays, col)
            if c:
                print("sysstat %s %s to %s (%d days): %s kB, %s kB per day"
                      % (col, c["from"], c["to"], c["days"], fmt(c["change"], 0),
                         fmt(c["per_day"], 0)))
        print("sysstat lines not understood: %d" % sys_unread)
    if args["csv"]:
        with open(args["csv"], "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(TABLE_HEAD)
            for r in rows + mem_rows:
                n = len(mem_snaps) if r in mem_rows else len(snaps)
                w.writerow(table_cells(r, n))
    if args["report"]:
        write_report(args["report"], args, snaps, skipped, files, run_lines, rows, mem_rows,
                     mem_snaps, sysdays, sys_unread)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
