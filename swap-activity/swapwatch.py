#!/usr/bin/env python3
"""swapwatch: is swap being read back, or only written?

Reads the text written by host-collect.sh (a series of samples of kernel,
cgroup and process counters plus the sysstat history) and prints rates,
reconciliation rows and a grade per check. Python standard library only.

Exit code: 0 OK, 1 WATCH, 2 HIGH, 3 UNKNOWN, 4 usage or unreadable file.
"""
import sys
from fractions import Fraction as F

VERSION = "1.0.0"
SOURCES = ("vm", "cg", "pr", "mi", "psi", "led")
# name, unit, WATCH limit, HIGH limit, direction ("up": bad when >=, "down": bad when <)
RULES = [
    ("swapin_rate", "pages/s", F(10), F(100), "up"),
    ("swapout_rate", "pages/s", F(100), F(1000), "up"),
    ("proc_majflt_rate", "faults/s", F(10), F(100), "up"),
    ("cg_refault_anon_rate", "pages/s", F(10), F(100), "up"),
    ("psi_mem_some_pct", "%", F(1), F(10), "up"),
    ("psi_mem_full_pct", "%", F(1, 2), F(5), "up"),
    ("stall_ms_per_ledger", "ms", F(30), F(300), "up"),
    ("swap_free_pct", "%", F(25), F(10), "down"),
    ("hist_swapin_max", "pages/s", F(10), F(100), "up"),
    ("hist_majflt_max", "faults/s", F(10), F(100), "up"),
]
COUNTERS = [
    ("vm", "pswpin"), ("vm", "pswpout"), ("vm", "pgmajfault"),
    ("vm", "workingset_refault_anon"), ("vm", "oom_kill"),
    ("cg", "pswpin"), ("cg", "pswpout"), ("cg", "pgmajfault"),
    ("cg", "workingset_refault_anon"),
    ("pr", "majflt"), ("pr", "minflt"),
    ("psi", "mem_some"), ("psi", "mem_full"), ("psi", "io_some"),
    ("psi", "io_full"), ("psi", "cgmem_some"), ("psi", "cgmem_full"),
    ("led", "seq"),
]
LEVELS = [("pr", "VmRSS"), ("pr", "VmSwap"), ("cg", "swap_current"),
          ("mi", "MemAvailable"), ("mi", "SwapFree")]


def fmt(v, d=3):
    """Fraction to text with d decimals, halves rounded away from zero."""
    if v is None:
        return "n/a"
    q = 10 ** d
    n = (abs(F(v)) * q * 2 + 1) // 2
    s = "%d.%0*d" % (n // q, d, n % q) if d else "%d" % n
    return ("-" + s) if v < 0 and n else s


def dec(s):
    try:
        return F(s)
    except (ValueError, ZeroDivisionError):
        return None


def parse(text):
    d = {"begin": {}, "container": {}, "samples": [], "sar": {"W": [], "B": []},
         "files": set(), "unreadable": 0, "restarts": 0, "ended": False}
    mode, cols = None, None
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("@"):
            p = line.split()
            if p[0] == "@begin":
                d["begin"] = dict(x.split("=", 1) for x in p[1:] if "=" in x)
                mode = None
            elif p[0] == "@container" and len(p) >= 2:
                d["container"][p[1]] = " ".join(p[2:])
                mode = None
            elif p[0] == "@sample":
                t = p[2][5:] if len(p) == 3 and p[2].startswith("t_ns=") else ""
                d["samples"].append({"t_ns": int(t) if t.isdigit() else None})
                mode = "sample"
            elif p[0] == "@sar" and len(p) == 3 and p[1] in ("W", "B"):
                mode, cols = p[1], None
                d["files"].add(p[2])
            elif p[0] == "@end":
                d["ended"], mode = True, None
            else:
                d["unreadable"] += 1
            continue
        if mode == "sample":
            p = line.split()
            if len(p) == 3 and p[0] in SOURCES and p[2].isdigit():
                d["samples"][-1][(p[0], p[1])] = int(p[2])
            else:
                d["unreadable"] += 1
        elif mode in ("W", "B"):
            p = line.split(";")
            if p[0] == "interval":
                cols = p
            elif "LINUX-RESTART" in line:
                d["restarts"] += 1
            elif cols and len(p) == len(cols):
                row = {"ts": p[1]}
                for k, v in zip(cols[2:], p[2:]):
                    row[k] = dec(v)
                d["sar"][mode].append(row)
            else:
                d["unreadable"] += 1
        else:
            d["unreadable"] += 1
    return d


def grade(v, watch, high, direction):
    if v is None:
        return "UNKNOWN"
    if direction == "up":
        return "HIGH" if v >= high else "WATCH" if v >= watch else "OK"
    return "HIGH" if v < high else "WATCH" if v < watch else "OK"


def analyze(text):
    d = parse(text)
    s = d["samples"]
    first, last = (s[0], s[-1]) if s else ({}, {})
    el = None
    if len(s) >= 2 and first.get("t_ns") is not None and last.get("t_ns") is not None:
        if last["t_ns"] > first["t_ns"]:
            el = last["t_ns"] - first["t_ns"]

    def delta(k):
        a, b = first.get(k), last.get(k)
        if len(s) < 2 or a is None or b is None or b < a:
            return None
        return b - a

    def rate(k):
        x = delta(k)
        return None if x is None or el is None else F(x * 10 ** 9, el)

    def pct(k):
        x = delta(k)
        return None if x is None or el is None else F(x * 1000 * 100, el)

    led = delta(("led", "seq"))
    if led == 0:
        led = None
    r = {"version": VERSION, "samples": len(s), "elapsed_ns": el, "ledgers": led,
         "unreadable": d["unreadable"], "ended": d["ended"], "begin": d["begin"],
         "container": d["container"], "restarts": d["restarts"]}
    r["s_per_ledger"] = None if el is None or led is None else F(el, led * 10 ** 9)
    r["counters"] = []
    for k in COUNTERS:
        x = delta(k)
        per_led = None if x is None or led is None else F(x, led)
        r["counters"].append((k, first.get(k), last.get(k), x, rate(k), per_led))
    r["levels"] = []
    for k in LEVELS:
        a, b = first.get(k), last.get(k)
        r["levels"].append((k, a, b, None if a is None or b is None else b - a))
    st, sf = last.get(("mi", "SwapTotal")), last.get(("mi", "SwapFree"))
    swap_used = None if st is None or sf is None else st - sf
    cgswap = last.get(("cg", "swap_current"))
    cgswap_kb = None if cgswap is None else cgswap // 1024
    pairs = [
        ("R1", "cgroup pswpin <= host pswpin", delta(("cg", "pswpin")), delta(("vm", "pswpin"))),
        ("R2", "cgroup pgmajfault <= host pgmajfault", delta(("cg", "pgmajfault")), delta(("vm", "pgmajfault"))),
        ("R3", "process majflt <= cgroup pgmajfault", delta(("pr", "majflt")), delta(("cg", "pgmajfault"))),
        ("R4", "cgroup refault_anon <= host refault_anon", delta(("cg", "workingset_refault_anon")),
         delta(("vm", "workingset_refault_anon"))),
        ("R5", "process VmSwap kB <= cgroup swap kB", last.get(("pr", "VmSwap")), cgswap_kb),
        ("R6", "cgroup swap kB <= host swap used kB", cgswap_kb, swap_used),
    ]
    r["reconcile"] = [(i, t, a, b, "UNKNOWN" if a is None or b is None else "OK" if a <= b else "VIOLATED")
                      for i, t, a, b in pairs]
    w, bb = d["sar"]["W"], d["sar"]["B"]
    days = {}
    for row in w:
        e = days.setdefault(row["ts"][:10], {"in": [], "out": [], "maj": []})
        if row.get("pswpin/s") is not None:
            e["in"].append(row["pswpin/s"])
        if row.get("pswpout/s") is not None:
            e["out"].append(row["pswpout/s"])
    for row in bb:
        e = days.setdefault(row["ts"][:10], {"in": [], "out": [], "maj": []})
        if row.get("majflt/s") is not None:
            e["maj"].append(row["majflt/s"])
    r["days"] = []
    for day in sorted(days):
        e = days[day]
        mean = lambda x: F(sum(x), len(x)) if x else None
        mx = lambda x: max(x) if x else None
        r["days"].append((day, len(e["in"]), mean(e["in"]), mx(e["in"]), mean(e["out"]), mx(e["out"]),
                          len(e["maj"]), mx(e["maj"])))
    allin = [x["pswpin/s"] for x in w if x.get("pswpin/s") is not None]
    allmaj = [x["majflt/s"] for x in bb if x.get("majflt/s") is not None]
    r["hist"] = {"files": len(d["files"]), "rows_W": len(w), "rows_B": len(bb),
                 "swapin_ge_watch": sum(1 for x in allin if x >= RULES[8][2]),
                 "swapin_nonzero": sum(1 for x in allin if x > 0)}
    some = delta(("psi", "mem_some"))
    values = {
        "swapin_rate": rate(("vm", "pswpin")),
        "swapout_rate": rate(("vm", "pswpout")),
        "proc_majflt_rate": rate(("pr", "majflt")),
        "cg_refault_anon_rate": rate(("cg", "workingset_refault_anon")),
        "psi_mem_some_pct": pct(("psi", "mem_some")),
        "psi_mem_full_pct": pct(("psi", "mem_full")),
        "stall_ms_per_ledger": None if some is None or led is None else F(some, 1000 * led),
        "swap_free_pct": None if not st or sf is None else F(sf * 100, st),
        "hist_swapin_max": max(allin) if allin else None,
        "hist_majflt_max": max(allmaj) if allmaj else None,
    }
    r["checks"] = [(n, values[n], u, wt, hi, dr, grade(values[n], wt, hi, dr)) for n, u, wt, hi, dr in RULES]
    g = [c[6] for c in r["checks"]]
    r["overall"] = ("HIGH" if "HIGH" in g else "UNKNOWN" if "UNKNOWN" in g
                    else "WATCH" if "WATCH" in g else "OK")
    r["exit"] = {"OK": 0, "WATCH": 1, "HIGH": 2, "UNKNOWN": 3}[r["overall"]]
    return r


def n(v):
    return "n/a" if v is None else str(v)


def render(r):
    o = ["swapwatch %s" % r["version"]]
    el = None if r["elapsed_ns"] is None else F(r["elapsed_ns"], 10 ** 9)
    o.append("window samples=%d elapsed_s=%s ledgers=%s s_per_ledger=%s unreadable_lines=%d complete=%s" % (
        r["samples"], fmt(el), n(r["ledgers"]), fmt(r["s_per_ledger"]), r["unreadable"],
        "yes" if r["ended"] else "no"))
    c = r["container"]
    same = "yes" if c.get("before") and c.get("before") == c.get("after") else "no" if len(c) == 2 else "n/a"
    o.append("container before=[%s] after=[%s] unchanged=%s" % (c.get("before", "n/a"), c.get("after", "n/a"), same))
    o.append("counter first last delta per_s per_ledger")
    for k, a, b, x, rt, pl in r["counters"]:
        o.append("counter %s.%s %s %s %s %s %s" % (k[0], k[1], n(a), n(b), n(x), fmt(rt, 6), fmt(pl, 6)))
    for k, a, b, x in r["levels"]:
        o.append("level %s.%s first=%s last=%s change=%s" % (k[0], k[1], n(a), n(b), n(x)))
    for i, t, a, b, s in r["reconcile"]:
        o.append("reconcile %s %s: %s <= %s %s" % (i, t, n(a), n(b), s))
    h = r["hist"]
    o.append("history files=%d rows_W=%d rows_B=%d restart_marks=%d intervals_swapin_nonzero=%d intervals_swapin_ge_%s=%d" % (
        h["files"], h["rows_W"], h["rows_B"], r["restarts"], h["swapin_nonzero"], fmt(RULES[8][2], 0), h["swapin_ge_watch"]))
    for day, ni, mi, xi, mo, xo, nm, xm in r["days"]:
        o.append("day %s n=%d pswpin_mean=%s pswpin_max=%s pswpout_mean=%s pswpout_max=%s n_B=%d majflt_max=%s" % (
            day, ni, fmt(mi), fmt(xi, 2), fmt(mo), fmt(xo, 2), nm, fmt(xm, 2)))
    for name, v, u, wt, hi, dr, g in r["checks"]:
        op = ">=" if dr == "up" else "<"
        o.append("check %s value=%s %s watch%s%s high%s%s grade=%s" % (
            name, fmt(v), u, op, fmt(wt, 1), op, fmt(hi, 1), g))
    o.append("overall=%s exit=%d" % (r["overall"], r["exit"]))
    return "\n".join(o) + "\n"


def main(argv):
    if len(argv) != 2 or argv[1].startswith("-"):
        sys.stderr.write("use: swapwatch.py COLLECT.txt\n")
        return 4
    try:
        with open(argv[1], encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError as e:
        sys.stderr.write("cannot read %s: %s\n" % (argv[1], e.strerror))
        return 4
    r = analyze(text)
    sys.stdout.write(render(r))
    return r["exit"]


if __name__ == "__main__":
    sys.exit(main(sys.argv))
