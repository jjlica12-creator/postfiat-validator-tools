#!/usr/bin/env python3
"""mutants.py - mutation run: does selftest.py notice when countsgrowth.py is wrong?

  python3 mutants.py            (run inside this folder; about 4 minutes)

Each mutant is the tool with one small change (text OLD replaced by NEW, first
place only).  The self-test must fail on every one.  Three changes that cannot
alter any output were taken out of the list after the first run: dropping the
empty-text test in parse_uptime (the pattern refuses empty text anyway), keeping
unlisted /proc fields (they are never printed), and dropping the final strip of
the report (every block already ends the same way).  Mutated copies live in a
temporary folder, which is removed.  Exit 0 = every mutant was caught.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
M = [
    # uptime text
    ('"year": 365 * 86400', '"year": 366 * 86400'),
    ('"day": 86400,', '"day": 86401,'),
    ('"hour": 3600', '"hour": 360'),
    ('"minute": 60', '"minute": 61'),
    ('"second": 1}', '"second": 2}'),
    ('if rank <= last_rank:', 'if rank < last_rank:'),
    ('if rank <= last_rank:', 'if False:'),
    ('if n == 0 or (n == 1) == bool(plural):', 'if (n == 1) == bool(plural):'),
    ('if n == 0 or (n == 1) == bool(plural):', 'if n == 0:'),
    ('total += n * UNIT_SECONDS[unit]', 'total = n * UNIT_SECONDS[unit]'),
    ('r"\\s*(\\d+) (year|day|hour|minute|second)(s?)\\s*", part)',
     'r"\\s*(\\d+) +(year|day|hour|minute|second)(s?)\\s*", part)'),
    ('m = re.fullmatch(r"\\s*(\\d+) (year', 'm = re.match(r"\\s*(\\d+) (year'),
    # times
    ('T(\\d\\d):(\\d\\d):(\\d\\d)(\\.\\d+)?Z", text or "")', 'T(\\d\\d):(\\d\\d):(\\d\\d)(\\.\\d+)?Z?", text or "")'),
    ('T(\\d\\d):(\\d\\d):(\\d\\d)(\\.\\d+)?Z", text or "")', 'T(\\d\\d):(\\d\\d):(\\d\\d)Z", text or "")'),
    ('datetime.datetime(y, mo, d, h, mi, s, tzinfo', 'datetime.datetime(y, mo, d, h, mi, 0, tzinfo'),
    ('datetime.datetime(y, mo, d, h, mi, s, tzinfo', 'datetime.datetime(y, mo, d, mi, h, s, tzinfo'),
    ('"%Y-%m-%dT%H:%M:%SZ")', '"%Y-%m-%dT%H:%MZ")'),
    # numbers
    ('if isinstance(v, bool):\n        return None', 'if isinstance(v, bool):\n        return Fraction(int(v))'),
    ('return Fraction(v) if v.is_finite() else None', 'return None'),
    ('re.fullmatch(r"-?\\d+", v):', 're.fullmatch(r"\\d+", v):'),
    ('re.fullmatch(r"-?\\d+", v):', 're.fullmatch(r"-?[\\d.]+", v):'),
    ('if x.denominator == 1:\n        return str(x.numerator)', 'if False:\n        return str(x.numerator)'),
    ('n = (scaled.numerator * 2 + scaled.denominator) // (scaled.denominator * 2)',
     'n = scaled.numerator // scaled.denominator'),
    ('n = (scaled.numerator * 2 + scaled.denominator) // (scaled.denominator * 2)',
     'n = (scaled.numerator * 2 + scaled.denominator - 1) // (scaled.denominator * 2)'),
    ('sign = "-" if x < 0 and n != 0 else ""', 'sign = "-" if x < 0 else ""'),
    ('sign = "-" if x < 0 and n != 0 else ""', 'sign = ""'),
    ('if places == 0:\n        return "%s%d" % (sign, n)', 'if places == 0:\n        return "%s%d.0" % (sign, n)'),
    ('scaled = abs(x) * scale', 'scaled = x * scale'),
    # kinds
    ('if name in EVENT_NAMES:\n        return "event"', 'if name in EVENT_NAMES:\n        return "object"'),
    ('if "::" in name:', 'if name.startswith("ripple::"):  # mutant\n        return "object"\n    if False:'),
    ('if "::" in name:', 'if ":" in name and False:'),
    ('if name in CACHE_NAMES:\n        return "cache size"', 'if name in CACHE_NAMES:\n        return "gauge"'),
    ('if name in DB_NAMES:\n        return "SQLite memory"', 'if name in DB_NAMES:\n        return "cache size"'),
    ('if name in STORE_NAMES:\n        return "node store total"', 'if name in STORE_NAMES:\n        return "other"'),
    ('if name in GAUGE_NAMES:\n        return "gauge"', 'if name in GAUGE_NAMES:\n        return "setting"'),
    ('if name in SETTING_NAMES:\n        return "setting"', 'if name in SETTING_NAMES:\n        return "other"'),
    ('"CachedView::hitExpired", ', ''),
    ('"local_txs", "read_queue"}', '"local_txs"}'),
    ('"fullbelow_size", ', ''),
    ('"treenode_track_size",\n', '\n'),
    ('"dbKBLedger", ', ''),
    ('"node_reads_hit", ', ''),
    ('"node_reads_duration_us"}', '"node_reads_duration"}'),
    ('"historical_perminute",\n', '\n'),
    ('"SLE_hit_rate", ', ''),
    ('"read_threads_running", ', ''),
    # snapshots
    ('if obj.get("taken_utc") is not None:\n            taken = parse_time(obj["taken_utc"])', 'if False:\n            taken = parse_time(obj["taken_utc"])'),
    ('if result.get("status") != "success":', 'if result.get("status") == "error!":'),
    ('memory[RESIDENT_PLUS_SWAP] = memory["VmRSS"] + memory["VmSwap"]', 'memory[RESIDENT_PLUS_SWAP] = memory["VmRSS"] - memory["VmSwap"]'),
    ('memory[RESIDENT_PLUS_SWAP] = memory["VmRSS"] + memory["VmSwap"]', 'memory[RESIDENT_PLUS_SWAP] = memory["VmRSS"] + memory["VmHWM"]'),
    ('if path.endswith(".jsonl"):', 'if path.endswith(".json"):'),
    ('items = [(i + 1, line) for i, line in enumerate(text.splitlines()) if line.strip()]', 'items = [(i, line) for i, line in enumerate(text.splitlines()) if line.strip()]'),
    ('items = [(i + 1, line) for i, line in enumerate(text.splitlines()) if line.strip()]', 'items = [(i + 1, line) for i, line in enumerate(l for l in text.splitlines() if l.strip())]'),
    ('skipped.append((origin, "not JSON"))\n                continue', 'continue'),
    ('if started is not None and abs(started - t) > SAME_RUN_TOLERANCE_S:', 'if started is not None and abs(started - t) >= SAME_RUN_TOLERANCE_S:'),
    ('if started is not None and abs(started - t) > SAME_RUN_TOLERANCE_S:', 'if False:'),
    ('snaps.sort(key=lambda s: s["uptime"])', 'pass'),
    ('snaps.sort(key=lambda s: s["uptime"])', 'snaps.sort(key=lambda s: -s["uptime"])'),
    ('files.append((path, hashlib.sha256(raw).hexdigest(), len(raw)))', 'files.append((path, hashlib.sha256(raw).hexdigest(), len(raw.decode("utf-8", "replace").strip())))'),
    ('files.append((path, hashlib.sha256(raw).hexdigest(), len(raw)))', 'files.append((path, hashlib.sha256(raw.strip()).hexdigest(), len(raw)))'),
    # one run
    ('SAME_RUN_TOLERANCE_S = 120', 'SAME_RUN_TOLERANCE_S = 119'),
    ('SAME_RUN_TOLERANCE_S = 120', 'SAME_RUN_TOLERANCE_S = 121'),
    ('if a["uptime"] == b["uptime"]:', 'if False:'),
    ('starts = [(s["taken"] - s["uptime"], s["origin"])', 'starts = [(s["taken"] + s["uptime"], s["origin"])'),
    ('ref = started if started is not None else (starts[0][0] if starts else None)', 'ref = starts[0][0] if starts else None'),
    ('if abs(t - ref) > SAME_RUN_TOLERANCE_S:\n            raise RunError("%s implies', 'if t - ref > SAME_RUN_TOLERANCE_S:\n            raise RunError("%s implies'),
    ('lo, hi = min(t for t, _ in starts), max(t for t, _ in starts)', 'lo, hi = max(t for t, _ in starts), min(t for t, _ in starts)'),
    ('fmt_time(ref + s["uptime"])))', 'fmt_time(ref)))'),
    # compare
    ('later = [v for v in series[1:] if v is not None]', 'later = [v for v in series if v is not None]'),
    ('later = [v for v in series[1:] if v is not None]', 'later = [v for v in series[-1:] if v is not None]'),
    ('lo = min(later) if later else None', 'lo = max(later) if later else None'),
    ('hi = max(later) if later else None', 'hi = min(later) if later else None'),
    ('if first is None or last is None:', 'if first is None:'),
    ('if first is None or last is None:', 'if last is None:'),
    ('row["change"] = last - first', 'row["change"] = hi - first'),
    ('row["change"] = last - first', 'row["change"] = first - last'),
    ('row["per_day"] = row["change"] * 86400 / span_s', 'row["per_day"] = row["change"] * 86400 / (span_s + 1)'),
    ('row["per_day"] = row["change"] * 86400 / span_s', 'row["per_day"] = row["change"]'),
    ('thr = max(Fraction(flat_abs), Fraction(flat_pct) / 100 * max(abs(first), abs(lo), abs(hi)))', 'thr = Fraction(flat_pct) / 100 * max(abs(first), abs(lo), abs(hi))'),
    ('thr = max(Fraction(flat_abs), Fraction(flat_pct) / 100 * max(abs(first), abs(lo), abs(hi)))', 'thr = max(Fraction(flat_abs), Fraction(flat_pct) / 100 * max(abs(first), abs(lo)))'),
    ('thr = max(Fraction(flat_abs), Fraction(flat_pct) / 100 * max(abs(first), abs(lo), abs(hi)))', 'thr = max(Fraction(flat_abs), Fraction(flat_pct) / 100 * max(abs(lo), abs(hi)))'),
    ('thr = max(Fraction(flat_abs), Fraction(flat_pct) / 100 * max(abs(first), abs(lo), abs(hi)))', 'thr = max(Fraction(flat_abs), Fraction(flat_pct) / 100 * max(abs(first), abs(hi)))'),
    ('thr = max(Fraction(flat_abs), Fraction(flat_pct) / 100 * max(abs(first), abs(lo), abs(hi)))', 'thr = max(Fraction(flat_abs), Fraction(flat_pct) / 100 * max(first, lo, hi))'),
    ('thr = max(Fraction(flat_abs), Fraction(flat_pct) / 100 * max(abs(first), abs(lo), abs(hi)))', 'thr = Fraction(flat_abs) + Fraction(flat_pct) / 100 * max(abs(first), abs(lo), abs(hi))'),
    ('if first < lo - thr:', 'if first <= lo - thr:'),
    ('if first < lo - thr:', 'if first < hi - thr:'),
    ('if first < lo - thr:', 'if first < lo:'),
    ('elif first > hi + thr:', 'elif first >= hi + thr:'),
    ('elif first > hi + thr:', 'elif first > lo + thr:'),
    ('elif first > hi + thr:', 'elif first > hi:'),
    # rows
    ('span = snaps[-1]["uptime"] - snaps[0]["uptime"]\n    names', 'span = snaps[-1]["uptime"]\n    names'),
    ('objs = [v for k, v in s["counters"].items() if kind_of(k) == "object"]', 'objs = [v for k, v in s["counters"].items() if "::" in k]'),
    ('objs = [v for k, v in s["counters"].items() if kind_of(k) == "object"]', 'objs = [v for k, v in s["counters"].items()]'),
    ('rows.sort(key=lambda r: (KIND_ORDER.index(r["kind"]), r["name"] == OBJECT_TOTAL, r["name"]))', 'rows.sort(key=lambda r: (KIND_ORDER.index(r["kind"]), r["name"]))'),
    ('rows.sort(key=lambda r: (KIND_ORDER.index(r["kind"]), r["name"] == OBJECT_TOTAL, r["name"]))', 'rows.sort(key=lambda r: (r["name"] == OBJECT_TOTAL, r["name"]))'),
    ('"node store total",\n              "gauge"', '"gauge",\n              "node store total"'),
    ('with_mem = [s for s in snaps if s["memory"]]', 'with_mem = list(snaps)'),
    ('if len(with_mem) < 2:', 'if len(with_mem) < 3:'),
    ('span = with_mem[-1]["uptime"] - with_mem[0]["uptime"]\n    rows', 'span = snaps[-1]["uptime"] - snaps[0]["uptime"]\n    rows'),
    ('for name in MEMORY_FIELDS + [RESIDENT_PLUS_SWAP]:', 'for name in MEMORY_FIELDS:'),
    ('if all(v is None for v in series):\n            continue', 'pass'),
    # sysstat
    ('wanted = {"memory": ["kbcommit", "kbmemused", "kbavail"], "swap": ["kbswpused"]}', 'wanted = {"memory": ["kbcommit", "kbmemused", "kbavail"], "swap": ["kbswpused"], "other": []}'),
    ('if block is None or cols is None or m is None or len(f) != len(cols):', 'if block is None or cols is None or m is None:'),
    ('if block is None or cols is None or m is None or len(f) != len(cols):\n            unread += 1', 'if block is None or cols is None or m is None or len(f) != len(cols):\n            unread += 0'),
    ('except (decimal.InvalidOperation, ValueError):\n            unread += 1', 'except (decimal.InvalidOperation, ValueError):\n            unread += 0'),
    ('tot[0] += 1\n            tot[1] += v', 'tot[0] += 1\n            tot[1] = v'),
    ('row[c] = tot / n if n else None', 'row[c] = tot if n else None'),
    ('full = [d for d in days if d[col + "_n"] >= 140]', 'full = [d for d in days if d[col + "_n"] > 140]'),
    ('full = [d for d in days if d[col + "_n"] >= 140]', 'full = [d for d in days if d[col + "_n"] >= 139]'),
    ('a, b = full[0], full[-1]', 'a, b = full[0], full[1]'),
    ('change = b[col] - a[col]', 'change = a[col] - b[col]'),
    ('"per_day": change / n_days}', '"per_day": change / len(full)}'),
    ('if len(full) < 2:\n        return None', 'if len(full) < 3:\n        return None'),
    # output
    ('p = 4 if r["kind"] == "gauge" else 1', 'p = 1'),
    ('return [r["name"], r["kind"], "%d/%d" % (r["listed"], n), fmt(r["first"], p), fmt(r["lo"], p),\n            fmt(r["hi"], p), fmt(r["last"], p)', 'return [r["name"], r["kind"], "%d/%d" % (r["listed"], n), fmt(r["first"], p), fmt(r["hi"], p),\n            fmt(r["lo"], p), fmt(r["last"], p)'),
    ('if r["name"] == OBJECT_TOTAL:\n            continue', 'pass'),
    ('for st in ["growing", "shrinking", "flat", "incomplete"] if (kind, st) in sc]', 'for st in ["flat", "growing", "shrinking", "incomplete"] if (kind, st) in sc]'),
    ('fmt(Fraction(span, 86400), 3))]', 'fmt(Fraction(span, 86400), 2))]'),
    ('for s in args["sources"]:\n        L.append("- " + s)', 'for s in args["sources"][:1]:\n        L.append("- " + s)'),
    ('L.append("| `%s` | %d | `%s` |" % (p, size, h))', 'L.append("| `%s` | %d | `%s` |" % (p, size, h[:60]))'),
    ('for origin, reason in skipped:\n        L.append("- skipped `%s`: %s" % (origin, reason))', 'pass'),
    ('for line in run_lines:\n        L.append("- " + line)', 'pass'),
    ('sel = [r for r in rows if r["kind"] == kind]\n        if not sel:\n            continue', 'sel = [r for r in rows if r["kind"] == kind]'),
    ('L.extend(md_table(mem_rows, len(mem_snaps)))', 'L.extend(md_table(mem_rows, len(snaps)))'),
    ('fmt(d["kbavail"], 0), d["kbswpused_n"], fmt(d["kbswpused"], 0)))', 'fmt(d["kbavail"], 0), d["kbcommit_n"], fmt(d["kbswpused"], 0)))'),
    ('% (d["day"], d["kbcommit_n"], fmt(d["kbcommit"], 0), fmt(d["kbmemused"], 0),', '% (d["day"], d["kbcommit_n"], fmt(d["kbcommit"], 0), fmt(d["kbavail"], 0),'),
    ('L.append(f.read().rstrip("\\n"))', 'L.append(f.read())'),
    ('for sec in args["sections"]:', 'for sec in args["sections"][1:]:'),
    ('if not args["files"]:\n        raise InputError("no input files")', 'pass'),
    ('if Fraction(decimal.Decimal(args[key])) < 0:', 'if Fraction(decimal.Decimal(args[key])) <= 0:'),
    ('if Fraction(decimal.Decimal(args[key])) < 0:', 'if False:'),
    ('if len(snaps) < 2:\n            raise InputError', 'if len(snaps) < 1:\n            raise InputError'),
    ('sys.stderr.write("countsgrowth: %s\\n" % e)\n        return 2', 'sys.stderr.write("countsgrowth: %s\\n" % e)\n        return 1'),
    ('return 3', 'return 2'),
    ('n = len(mem_snaps) if r in mem_rows else len(snaps)', 'n = len(snaps)'),
    ('for r in rows + mem_rows:', 'for r in rows:'),
    ('for line in text_table(mem_rows, len(mem_snaps)):', 'for line in text_table(mem_rows, len(snaps)):'),
    ('print("sysstat lines not understood: %d" % sys_unread)', 'print("sysstat lines not understood: %d" % 0)'),
    ('for col in ["kbcommit", "kbswpused", "kbmemused"]:\n            c = sysstat_change(sysdays, col)\n            if c:\n                print(', 'for col in ["kbcommit", "kbmemused", "kbswpused"]:\n            c = sysstat_change(sysdays, col)\n            if c:\n                print('),
]


def main():
    with open(os.path.join(HERE, "countsgrowth.py"), encoding="utf-8") as f:
        src = f.read()
    T = tempfile.mkdtemp(prefix="countsgrowth-mutants.")
    caught = survived = broken = 0
    try:
        for i, (old, new) in enumerate(M, 1):
            if old not in src:
                broken += 1
                print("m%03d NOT APPLIED (text not found): %r" % (i, old[:60]))
                continue
            path = os.path.join(T, "mutant.py")
            with open(path, "w", encoding="utf-8") as f:
                f.write(src.replace(old, new, 1))
            env = dict(os.environ, COUNTSGROWTH_TOOL=path, PYTHONDONTWRITEBYTECODE="1")
            p = subprocess.run([sys.executable, os.path.join(HERE, "selftest.py")], cwd=HERE,
                               env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               universal_newlines=True)
            if p.returncode != 0:
                caught += 1
                print("m%03d caught    %r -> %r" % (i, old[:44], new[:44]))
            else:
                survived += 1
                print("m%03d SURVIVED  %r -> %r" % (i, old[:44], new[:44]))
    finally:
        if T and os.path.isdir(T) and os.path.basename(T).startswith("countsgrowth-mutants."):
            shutil.rmtree(T)
    print("%d mutants, %d caught, %d survived, %d not applied" % (len(M), caught, survived, broken))
    return 0 if survived == 0 and broken == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
