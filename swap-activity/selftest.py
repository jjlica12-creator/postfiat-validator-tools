#!/usr/bin/env python3
"""Self-test for swapwatch.py and host-collect.sh. One line per check.

Every input is built here from a hand-written base (two samples 900 s apart,
300 ledgers, all counters still) plus the change a case names. Expected values
were worked out by hand from the limits in NOTE.md, not taken from the tool.
Use: python3 selftest.py            (SWAPWATCH_PATH=<file> tests another copy)
"""
import importlib.util, os, subprocess, sys, tempfile, shutil
from fractions import Fraction as F

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.environ.get("SWAPWATCH_PATH", os.path.join(HERE, "swapwatch.py"))
spec = importlib.util.spec_from_file_location("swapwatch_under_test", TOOL)
sw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sw)

T0 = 1800000000 * 10 ** 9
BASE = {
    ("vm", "pswpin"): 50000, ("vm", "pswpout"): 800000, ("vm", "pgmajfault"): 160000,
    ("vm", "workingset_refault_anon"): 51000, ("vm", "oom_kill"): 0,
    ("cg", "pswpin"): 46000, ("cg", "pswpout"): 790000, ("cg", "pgmajfault"): 41000,
    ("cg", "workingset_refault_anon"): 46900, ("cg", "swap_current"): 3355443200,
    ("pr", "minflt"): 1700000, ("pr", "majflt"): 39000, ("pr", "VmRSS"): 1500000, ("pr", "VmSwap"): 3200000,
    ("mi", "MemTotal"): 4000000, ("mi", "MemAvailable"): 1600000,
    ("mi", "SwapTotal"): 8000000, ("mi", "SwapFree"): 4000000,
    ("psi", "mem_some"): 26000000, ("psi", "mem_full"): 24000000,
    ("psi", "io_some"): 5500000000, ("psi", "io_full"): 5200000000,
    ("psi", "cgmem_some"): 20000000, ("psi", "cgmem_full"): 19000000,
    ("led", "seq"): 9000000,
}
W_HEAD = "interval;timestamp;pswpin/s;pswpout/s"
B_HEAD = "interval;timestamp;pgpgin/s;pgpgout/s;fault/s;majflt/s;pgfree/s;pgscank/s;pgscand/s;pgsteal/s;%vmeff"
W_BASE = [("2026-12-20 00:10:00", "0.02", "0.00"), ("2026-12-20 00:20:00", "0.04", "1.50"),
          ("2026-12-21 00:10:00", "0.00", "0.00")]
B_BASE = [("2026-12-20 00:10:00", "0.05"), ("2026-12-20 00:20:00", "2.50"), ("2026-12-21 00:10:00", "0.01")]
ALL_OK = {r[0]: "OK" for r in sw.RULES}
WINDOW = ["swapin_rate", "swapout_rate", "proc_majflt_rate", "cg_refault_anon_rate",
          "psi_mem_some_pct", "psi_mem_full_pct", "stall_ms_per_ledger"]


def sample(i, t, vals):
    out = ["@sample %d t_ns=%s" % (i, t)]
    for (src, name), v in vals.items():
        out.append("%s %s %s" % (src, name, v))
    return out


def build(d=None, last=None, drop=(), first_drop=(), ledgers=300, secs_ns=900 * 10 ** 9, w=W_BASE, b=B_BASE,
          samples=2, extra=(), middle=None):
    """d: counter -> increase between first and last; last: counter -> value in the last sample."""
    a = dict(BASE)
    z = dict(BASE)
    z[("led", "seq")] += ledgers
    for k, v in (d or {}).items():
        z[k] = BASE[k] + v
    z.update(last or {})
    for k in drop:
        z.pop(k)
    for k in first_drop:
        a.pop(k)
    o = ["@begin collector=1 kernel=test pagesize=4096 n=%d interval=900" % samples,
         "@container before StartedAt=x RestartCount=0"]
    if samples >= 1:
        o += sample(1, T0, a)
    if middle is not None:
        o += sample(2, T0 + 1, middle)
    if samples >= 2:
        o += sample(3 if middle is not None else 2, T0 + secs_ns, z)
    o += list(extra)
    if w is not None:
        o += ["@sar W file=sa20", W_HEAD] + ["600;%s UTC;%s;%s" % r for r in w]
    if b is not None:
        o += ["@sar B file=sa20", B_HEAD] + ["600;%s UTC;1.00;2.00;3.00;%s;4.00;5.00;6.00;7.00;8.00" % r for r in b]
    o += ["@container after StartedAt=x RestartCount=0", "@end"]
    return "\n".join(o) + "\n"


FAILS = 0
COUNT = 0


def ck(name, got, want):
    global FAILS, COUNT
    COUNT += 1
    if got == want:
        print("ok   %s" % name)
    else:
        FAILS += 1
        print("FAIL %s got=%r want=%r" % (name, got, want))


def grades(r):
    return {c[0]: c[6] for c in r["checks"]}


def val(r, name, d=3):
    return {c[0]: sw.fmt(c[1], d) for c in r["checks"]}[name]


def case(name, want_grades, want_overall, want_exit, **kw):
    try:
        r = sw.analyze(build(**kw))
        exp = dict(ALL_OK)
        exp.update(want_grades)
        ck(name + " grades", grades(r), exp)
        ck(name + " overall", (r["overall"], r["exit"]), (want_overall, want_exit))
        return r
    except Exception as e:  # a crash is a failed case, not a stopped run
        ck(name + " ran", "crash %s: %s" % (type(e).__name__, e), "no crash")
        return None


def section(fn):
    try:
        fn()
    except Exception as e:
        ck(fn.__name__ + " ran", "crash %s: %s" % (type(e).__name__, e), "no crash")


def t_base():
    r = case("base all still", {}, "OK", 0)
    ck("base elapsed", sw.fmt(F(r["elapsed_ns"], 10 ** 9)), "900.000")
    ck("base ledgers", r["ledgers"], 300)
    ck("base s_per_ledger", sw.fmt(r["s_per_ledger"]), "3.000")
    ck("base swap_free_pct", val(r, "swap_free_pct"), "50.000")
    ck("base hist_swapin_max", val(r, "hist_swapin_max"), "0.040")
    ck("base hist_majflt_max", val(r, "hist_majflt_max"), "2.500")
    ck("base hist counts", (r["hist"]["files"], r["hist"]["rows_W"], r["hist"]["rows_B"],
                            r["hist"]["swapin_nonzero"], r["hist"]["swapin_ge_watch"]), (1, 3, 3, 2, 0))
    ck("base day rows", [(x[0], x[1], sw.fmt(x[2]), sw.fmt(x[3], 2), sw.fmt(x[4]), sw.fmt(x[5], 2), x[6], sw.fmt(x[7], 2))
                         for x in r["days"]],
       [("2026-12-20", 2, "0.030", "0.04", "0.750", "1.50", 2, "2.50"),
        ("2026-12-21", 1, "0.000", "0.00", "0.000", "0.00", 1, "0.01")])
    ck("base reconcile", [x[4] for x in r["reconcile"]], ["OK"] * 6)
    ck("base reconcile R5 R6 figures", [(x[2], x[3]) for x in r["reconcile"][4:]], [(3200000, 3276800), (3276800, 4000000)])
    ck("base unreadable complete", (r["unreadable"], r["ended"], r["samples"]), (0, True, 2))


def t_values():
    r = sw.analyze(build(d={("vm", "pswpin"): 450, ("pr", "majflt"): 90, ("psi", "mem_some"): 1800000,
                            ("psi", "mem_full"): 900000, ("vm", "pswpout"): 1350,
                            ("cg", "workingset_refault_anon"): 225}))
    ck("value swapin_rate 450/900", val(r, "swapin_rate"), "0.500")
    ck("value swapout_rate 1350/900", val(r, "swapout_rate"), "1.500")
    ck("value proc_majflt_rate 90/900", val(r, "proc_majflt_rate"), "0.100")
    ck("value cg_refault 225/900", val(r, "cg_refault_anon_rate"), "0.250")
    ck("value psi some 1.8s of 900s", val(r, "psi_mem_some_pct"), "0.200")
    ck("value psi full 0.9s of 900s", val(r, "psi_mem_full_pct"), "0.100")
    ck("value stall 1800ms over 300 ledgers", val(r, "stall_ms_per_ledger"), "6.000")
    row = {x[0]: x for x in r["counters"]}
    ck("counter row vm.pswpin", (row[("vm", "pswpin")][1:4], sw.fmt(row[("vm", "pswpin")][4], 6), sw.fmt(row[("vm", "pswpin")][5], 6)),
       ((50000, 50450, 450), "0.500000", "1.500000"))
    ck("counter row pr.majflt per ledger", sw.fmt(row[("pr", "majflt")][5], 6), "0.300000")
    r = sw.analyze(build(d={("vm", "pswpin"): 1801}, secs_ns=900500000000, ledgers=250))
    ck("value uneven window 1801/900.5", (sw.fmt(F(r["elapsed_ns"], 10 ** 9)), val(r, "swapin_rate"), sw.fmt(r["s_per_ledger"])),
       ("900.500", "2.000", "3.602"))
    r = sw.analyze(build(last={("pr", "VmSwap"): 3198000, ("pr", "VmRSS"): 1502500}))
    lv = {x[0]: x for x in r["levels"]}
    ck("level VmSwap falls", lv[("pr", "VmSwap")][1:], (3200000, 3198000, -2000))
    ck("level VmRSS rises", lv[("pr", "VmRSS")][3], 2500)
    ck("fmt half up", [sw.fmt(F(1, 8), 2), sw.fmt(F(-1, 8), 2), sw.fmt(F(1, 3)), sw.fmt(F(1, 2000)), sw.fmt(F(-1, 10 ** 6)),
                       sw.fmt(None), sw.fmt(F(7, 2), 0), sw.fmt(F(12345, 1000), 1)],
       ["0.13", "-0.13", "0.333", "0.001", "0.000", "n/a", "4", "12.3"])


def t_bounds():
    for chk, key in (("swapin_rate", ("vm", "pswpin")), ("proc_majflt_rate", ("pr", "majflt")),
                     ("cg_refault_anon_rate", ("cg", "workingset_refault_anon"))):
        case(chk + " 8999 in 900 s below watch", {}, "OK", 0, d={key: 8999})
        case(chk + " 9000 in 900 s at watch", {chk: "WATCH"}, "WATCH", 1, d={key: 9000})
        case(chk + " 89999 in 900 s below high", {chk: "WATCH"}, "WATCH", 1, d={key: 89999})
        case(chk + " 90000 in 900 s at high", {chk: "HIGH"}, "HIGH", 2, d={key: 90000})
    k = ("vm", "pswpout")
    case("swapout_rate 89999 below watch", {}, "OK", 0, d={k: 89999})
    case("swapout_rate 90000 at watch", {"swapout_rate": "WATCH"}, "WATCH", 1, d={k: 90000})
    case("swapout_rate 899999 below high", {"swapout_rate": "WATCH"}, "WATCH", 1, d={k: 899999})
    case("swapout_rate 900000 at high", {"swapout_rate": "HIGH"}, "HIGH", 2, d={k: 900000})
    k = ("psi", "mem_some")  # 600 ledgers keep the per-ledger check apart: 15 ms and 150 ms a ledger
    case("psi_some 8999999 us below 1 %", {}, "OK", 0, d={k: 8999999}, ledgers=600)
    case("psi_some 9000000 us at 1 %", {"psi_mem_some_pct": "WATCH"}, "WATCH", 1, d={k: 9000000}, ledgers=600)
    case("psi_some 89999999 us below 10 %", {"psi_mem_some_pct": "WATCH", "stall_ms_per_ledger": "WATCH"}, "WATCH", 1,
         d={k: 89999999}, ledgers=600)
    case("psi_some 90000000 us at 10 %", {"psi_mem_some_pct": "HIGH", "stall_ms_per_ledger": "WATCH"}, "HIGH", 2,
         d={k: 90000000}, ledgers=600)
    k = ("psi", "mem_full")
    case("psi_full 4499999 us below 0.5 %", {}, "OK", 0, d={k: 4499999})
    case("psi_full 4500000 us at 0.5 %", {"psi_mem_full_pct": "WATCH"}, "WATCH", 1, d={k: 4500000})
    case("psi_full 44999999 us below 5 %", {"psi_mem_full_pct": "WATCH"}, "WATCH", 1, d={k: 44999999})
    case("psi_full 45000000 us at 5 %", {"psi_mem_full_pct": "HIGH"}, "HIGH", 2, d={k: 45000000})
    k = ("psi", "mem_some")  # 150 ledgers (6 s each): 30 ms a ledger is 0.5 % of the time, 300 ms is 5 %
    case("stall 4499999 us over 150 ledgers below 30 ms", {}, "OK", 0, d={k: 4499999}, ledgers=150)
    case("stall 4500000 us over 150 ledgers at 30 ms", {"stall_ms_per_ledger": "WATCH"}, "WATCH", 1, d={k: 4500000}, ledgers=150)
    case("stall 44999999 us over 150 ledgers below 300 ms", {"stall_ms_per_ledger": "WATCH", "psi_mem_some_pct": "WATCH"},
         "WATCH", 1, d={k: 44999999}, ledgers=150)
    case("stall 45000000 us over 150 ledgers at 300 ms", {"stall_ms_per_ledger": "HIGH", "psi_mem_some_pct": "WATCH"},
         "HIGH", 2, d={k: 45000000}, ledgers=150)
    k = ("mi", "SwapFree")  # SwapTotal 8000000 kB; cgroup swap is 3276800 kB
    case("swap_free 2000000 of 8000000 at 25 %", {}, "OK", 0, last={k: 2000000})
    case("swap_free 1999999 below 25 %", {"swap_free_pct": "WATCH"}, "WATCH", 1, last={k: 1999999})
    case("swap_free 800000 at 10 %", {"swap_free_pct": "WATCH"}, "WATCH", 1, last={k: 800000})
    case("swap_free 799999 below 10 %", {"swap_free_pct": "HIGH"}, "HIGH", 2, last={k: 799999})
    for v, g in (("9.99", "OK"), ("10.00", "WATCH"), ("99.99", "WATCH"), ("100.00", "HIGH")):
        ov = {"OK": ("OK", 0), "WATCH": ("WATCH", 1), "HIGH": ("HIGH", 2)}[g]
        r = case("hist_swapin_max %s" % v, {} if g == "OK" else {"hist_swapin_max": g}, ov[0], ov[1],
                 w=W_BASE + [("2026-12-21 00:20:00", v, "0.00")])
        ck("hist_swapin_max %s count at or above watch" % v, r["hist"]["swapin_ge_watch"], 0 if g == "OK" else 1)
        case("hist_majflt_max %s" % v, {} if g == "OK" else {"hist_majflt_max": g}, ov[0], ov[1],
             b=B_BASE + [("2026-12-21 00:20:00", v)])


def t_unknown():
    one = [(("vm", "pswpin"), ["swapin_rate"]), (("vm", "pswpout"), ["swapout_rate"]),
           (("pr", "majflt"), ["proc_majflt_rate"]), (("cg", "workingset_refault_anon"), ["cg_refault_anon_rate"]),
           (("psi", "mem_some"), ["psi_mem_some_pct", "stall_ms_per_ledger"]), (("psi", "mem_full"), ["psi_mem_full_pct"]),
           (("led", "seq"), ["stall_ms_per_ledger"]), (("mi", "SwapFree"), ["swap_free_pct"]),
           (("mi", "SwapTotal"), ["swap_free_pct"])]
    for key, chks in one:
        case("missing %s.%s in last sample" % key, {c: "UNKNOWN" for c in chks}, "UNKNOWN", 3, drop=[key])
    for key, chks in one[:7]:
        case("missing %s.%s in first sample" % key, {c: "UNKNOWN" for c in chks}, "UNKNOWN", 3, first_drop=[key])
        case("%s.%s goes backwards" % key, {c: "UNKNOWN" for c in chks}, "UNKNOWN", 3, d={key: -1})
    case("SwapTotal 0", {"swap_free_pct": "UNKNOWN"}, "UNKNOWN", 3, last={("mi", "SwapTotal"): 0, ("mi", "SwapFree"): 0})
    case("ledger did not move", {"stall_ms_per_ledger": "UNKNOWN"}, "UNKNOWN", 3, ledgers=0)
    case("no swap history", {"hist_swapin_max": "UNKNOWN"}, "UNKNOWN", 3, w=None)
    case("no paging history", {"hist_majflt_max": "UNKNOWN"}, "UNKNOWN", 3, b=None)
    case("swap history header only", {"hist_swapin_max": "UNKNOWN"}, "UNKNOWN", 3, w=[])
    r = case("one sample", {c: "UNKNOWN" for c in WINDOW}, "UNKNOWN", 3, samples=1)
    ck("one sample has no differences", {x[3] for x in r["counters"]}, {None})
    case("no sample", {c: "UNKNOWN" for c in WINDOW + ["swap_free_pct"]}, "UNKNOWN", 3, samples=0)
    case("equal sample times", {c: "UNKNOWN" for c in WINDOW[:6]}, "UNKNOWN", 3, secs_ns=0)
    case("sample times go backwards", {c: "UNKNOWN" for c in WINDOW[:6]}, "UNKNOWN", 3, secs_ns=-5)
    r = sw.analyze(build().replace("t_ns=%d" % T0, "t_ns=17N"))
    ck("unreadable first time", ([grades(r)[c] for c in WINDOW[:6]], grades(r)["stall_ms_per_ledger"]), (["UNKNOWN"] * 6, "OK"))
    r = sw.analyze("")
    ck("empty input", (set(grades(r).values()), r["overall"], r["exit"], r["ended"]), ({"UNKNOWN"}, "UNKNOWN", 3, False))
    r = sw.analyze(build().replace("led seq 9000300", "led seq "))
    ck("blank ledger line", (grades(r)["stall_ms_per_ledger"], r["unreadable"]), ("UNKNOWN", 1))


def t_overall():
    case("HIGH beats UNKNOWN", {"swapin_rate": "HIGH", "swapout_rate": "UNKNOWN"}, "HIGH", 2,
         d={("vm", "pswpin"): 90000}, drop=[("vm", "pswpout")])
    case("UNKNOWN beats WATCH", {"swapin_rate": "WATCH", "swapout_rate": "UNKNOWN"}, "UNKNOWN", 3,
         d={("vm", "pswpin"): 9000}, drop=[("vm", "pswpout")])
    case("HIGH beats WATCH", {"swapin_rate": "HIGH", "proc_majflt_rate": "WATCH"}, "HIGH", 2,
         d={("vm", "pswpin"): 90000, ("pr", "majflt"): 9000})


def t_parse():
    mid = {k: 1 for k in BASE}
    r = case("middle sample is not an end point", {}, "OK", 0, middle=mid)
    ck("middle sample counted", r["samples"], 3)
    r = sw.analyze(build(extra=["this is not a counter line", "vm pswpin x", "zz pswpin 5", "vm pswpin 5 6"]))
    ck("unreadable sample lines counted", r["unreadable"], 4)
    r = sw.analyze(build() + "stray line after the end\n@what\n")
    ck("unreadable lines outside a block", r["unreadable"], 2)
    r = sw.analyze(build().replace("@end\n", ""))
    ck("missing end mark", r["ended"], False)
    txt = build().replace(W_HEAD + "\n", W_HEAD + "\n-1;2026-12-20 00:05:00 UTC;LINUX-RESTART\t(2 CPU)\n")
    r = sw.analyze(txt)
    ck("restart mark", (r["restarts"], r["unreadable"], r["hist"]["rows_W"]), (1, 0, 3))
    r = sw.analyze(build().replace("600;2026-12-20 00:20:00 UTC;0.04;1.50", "600;2026-12-20 00:20:00 UTC;0.04"))
    ck("short history row is unreadable", (r["unreadable"], r["hist"]["rows_W"], val(r, "hist_swapin_max")), (1, 2, "0.020"))
    r = sw.analyze(build().replace("600;2026-12-20 00:20:00 UTC;0.04;1.50", "600;2026-12-20 00:20:00 UTC;abc;1.50"))
    ck("non-number in history is skipped", (r["hist"]["rows_W"], val(r, "hist_swapin_max"), r["days"][0][1]), (3, "0.020", 1))
    swapped = build().replace(B_HEAD, "interval;timestamp;majflt/s;pgpgout/s;fault/s;pgpgin/s;pgfree/s;pgscank/s;pgscand/s;pgsteal/s;%vmeff")
    ck("history column found by name", val(sw.analyze(swapped), "hist_majflt_max"), "1.000")
    two = build().replace("@sar B file=sa20", "@sar B file=sa21")
    ck("history file count", sw.analyze(two)["hist"]["files"], 2)
    r = sw.analyze(build().replace("@container after StartedAt=x RestartCount=0", "@container after StartedAt=y RestartCount=1"))
    ck("container change shown", "unchanged=no" in sw.render(r), True)
    ck("container same shown", "unchanged=yes" in sw.render(sw.analyze(build())), True)


def t_reconcile():
    def st(**kw):
        return [x[4] for x in sw.analyze(build(**kw))["reconcile"]]
    ok = ["OK"] * 6
    exp = lambda i, s: ok[:i] + [s] + ok[i + 1:]
    ck("R1 violated", st(d={("cg", "pswpin"): 5, ("vm", "pswpin"): 4}), exp(0, "VIOLATED"))
    ck("R1 equal is ok", st(d={("cg", "pswpin"): 5, ("vm", "pswpin"): 5}), ok)
    ck("R2 violated, R3 ok", st(d={("cg", "pgmajfault"): 7, ("vm", "pgmajfault"): 6}), exp(1, "VIOLATED"))
    ck("R3 violated", st(d={("pr", "majflt"): 3, ("cg", "pgmajfault"): 2, ("vm", "pgmajfault"): 2}), exp(2, "VIOLATED"))
    ck("R4 violated", st(d={("cg", "workingset_refault_anon"): 2, ("vm", "workingset_refault_anon"): 1}), exp(3, "VIOLATED"))
    ck("R5 violated", st(last={("pr", "VmSwap"): 3276801}), exp(4, "VIOLATED"))
    ck("R5 equal is ok", st(last={("pr", "VmSwap"): 3276800}), ok)
    ck("R6 violated", st(last={("mi", "SwapFree"): 4723201}), exp(5, "VIOLATED"))
    ck("R6 equal is ok", st(last={("mi", "SwapFree"): 4723200}), ok)
    ck("R1 unknown", st(drop=[("cg", "pswpin")]), exp(0, "UNKNOWN"))
    ck("R2 R3 unknown", st(drop=[("cg", "pgmajfault")]), ["OK", "UNKNOWN", "UNKNOWN", "OK", "OK", "OK"])
    ck("R4 unknown", st(drop=[("vm", "workingset_refault_anon")]), exp(3, "UNKNOWN"))
    ck("R5 R6 unknown", st(drop=[("cg", "swap_current")]), ok[:4] + ["UNKNOWN", "UNKNOWN"])
    ck("R6 unknown without SwapTotal", st(drop=[("mi", "SwapTotal")]), exp(5, "UNKNOWN"))
    r = sw.analyze(build(d={("pr", "majflt"): 3}))
    ck("violated row does not change grades", (grades(r), r["overall"], r["reconcile"][2][4]), (ALL_OK, "OK", "VIOLATED"))
    ck("cgroup swap bytes to kB rounds down", sw.analyze(build(last={("cg", "swap_current"): 3355444223}))["reconcile"][5][2], 3276800)


def t_render():
    out = sw.render(sw.analyze(build(d={("vm", "pswpin"): 450})))
    L = out.splitlines()
    ck("render first line", L[0], "swapwatch %s" % sw.VERSION)
    ck("render window line", L[1], "window samples=2 elapsed_s=900.000 ledgers=300 s_per_ledger=3.000 unreadable_lines=0 complete=yes")
    ck("render counter line", "counter vm.pswpin 50000 50450 450 0.500000 1.500000" in L, True)
    ck("render level line", "level pr.VmSwap first=3200000 last=3200000 change=0" in L, True)
    ck("render reconcile line", "reconcile R5 process VmSwap kB <= cgroup swap kB: 3200000 <= 3276800 OK" in L, True)
    ck("render history line", "history files=1 rows_W=3 rows_B=3 restart_marks=0 intervals_swapin_nonzero=2 intervals_swapin_ge_10=0" in L, True)
    ck("render day line", "day 2026-12-20 n=2 pswpin_mean=0.030 pswpin_max=0.04 pswpout_mean=0.750 pswpout_max=1.50 n_B=2 majflt_max=2.50" in L, True)
    ck("render check line up", "check swapin_rate value=0.500 pages/s watch>=10.0 high>=100.0 grade=OK" in L, True)
    ck("render check line down", "check swap_free_pct value=50.000 % watch<25.0 high<10.0 grade=OK" in L, True)
    ck("render check line half", "check psi_mem_full_pct value=0.000 % watch>=0.5 high>=5.0 grade=OK" in L, True)
    ck("render last line", L[-1], "overall=OK exit=0")
    ck("render line count", len(L), 3 + 1 + 18 + 5 + 6 + 1 + 2 + 10 + 1)
    out = sw.render(sw.analyze(build(drop=[("vm", "pswpin")], w=None)))
    ck("render unknown value", "check swapin_rate value=n/a pages/s watch>=10.0 high>=100.0 grade=UNKNOWN" in out, True)
    ck("render unknown counter", "counter vm.pswpin 50000 n/a n/a n/a n/a" in out, True)
    ck("render unknown overall", out.splitlines()[-1], "overall=UNKNOWN exit=3")


def t_cli():
    tmp = tempfile.mkdtemp(prefix="swapwatch-selftest-")
    try:
        def run(args):
            p = subprocess.run([sys.executable, TOOL] + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            return p.returncode, p.stdout, p.stderr
        codes = []
        for nm, kw in (("ok", {}), ("watch", {"d": {("vm", "pswpin"): 9000}}), ("high", {"d": {("vm", "pswpin"): 90000}}),
                       ("unknown", {"w": None})):
            f = os.path.join(tmp, nm + ".txt")
            open(f, "w").write(build(**kw))
            rc, out, err = run([f])
            codes.append((rc, out.splitlines()[-1], err))
        ck("cli exit codes", codes, [(0, "overall=OK exit=0", ""), (1, "overall=WATCH exit=1", ""),
                                     (2, "overall=HIGH exit=2", ""), (3, "overall=UNKNOWN exit=3", "")])
        rc, out, err = run([os.path.join(tmp, "absent.txt")])
        ck("cli missing file", (rc, out, err.startswith("cannot read")), (4, "", True))
        rc, out, err = run([])
        ck("cli no argument", (rc, out, err), (4, "", "use: swapwatch.py COLLECT.txt\n"))
        # collector on a made-up /proc tree (no docker, no node)
        root = os.path.join(tmp, "root")
        cg = os.path.join(root, "sys/fs/cgroup/system.slice/box.scope")
        for dd in (os.path.join(root, "proc/77"), os.path.join(root, "proc/pressure"), cg, os.path.join(root, "sa")):
            os.makedirs(dd)
        wr = lambda p, s: open(os.path.join(root, p), "w").write(s)
        wr("proc/77/cgroup", "0::/system.slice/box.scope\n")
        wr("proc/vmstat", "nr_free_pages 9\npswpin 11\npswpout 12\npgmajfault 13\nworkingset_refault_anon 14\noom_kill 0\npswpin_x 99\n")
        wr("sys/fs/cgroup/system.slice/box.scope/memory.stat", "anon 5\npswpin 21\npswpout 22\npgmajfault 23\nworkingset_refault_anon 24\n")
        wr("sys/fs/cgroup/system.slice/box.scope/memory.swap.current", "2048\n")
        wr("sys/fs/cgroup/system.slice/box.scope/memory.pressure",
           "some avg10=0.00 avg60=0.00 avg300=0.00 total=51\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=52\n")
        wr("proc/77/stat", "77 (post fiat) d) S 1 77 77 0 -1 4194560 31 0 32 0 5 6 0 0 20 0 23 0 100 1 2\n")
        wr("proc/77/status", "Name:\tx\nVmRSS:\t    41 kB\nVmSwap:\t    42 kB\nVmSwapX:\t 9 kB\n")
        wr("proc/meminfo", "MemTotal:  61 kB\nMemAvailable: 62 kB\nSwapCached: 9 kB\nSwapTotal: 63 kB\nSwapFree: 64 kB\n")
        wr("proc/pressure/memory", "some avg10=0.00 avg60=0.00 avg300=0.00 total=71\nfull avg10=0.00 avg60=0.00 avg300=0.00 total=72\n")
        wr("proc/pressure/io", "some avg10=0.90 avg60=0.16 avg300=0.03 total=73\nfull avg10=0.90 avg60=0.16 avg300=0.03 total=74\n")
        wr("seq", "81\n")
        wr("sa/sa20", "")
        wr("sa/sa20.W", W_HEAD + "\n600;2026-12-20 00:10:00 UTC;0.02;0.00\n")
        wr("sa/sa20.B", B_HEAD + "\n600;2026-12-20 00:10:00 UTC;1.00;2.00;3.00;0.05;4.00;5.00;6.00;7.00;8.00\n")
        env = dict(os.environ, ROOT=root, PID="77")
        p = subprocess.run(["bash", os.path.join(HERE, "host-collect.sh"), "2", "1"], stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, text=True, env=env)
        d = sw.parse(p.stdout)
        got = {k: v for k, v in d["samples"][-1].items() if k != "t_ns"} if d["samples"] else {}
        want = {("vm", "pswpin"): 11, ("vm", "pswpout"): 12, ("vm", "pgmajfault"): 13, ("vm", "workingset_refault_anon"): 14,
                ("vm", "oom_kill"): 0, ("cg", "pswpin"): 21, ("cg", "pswpout"): 22, ("cg", "pgmajfault"): 23,
                ("cg", "workingset_refault_anon"): 24, ("cg", "swap_current"): 2048, ("pr", "minflt"): 31, ("pr", "majflt"): 32,
                ("pr", "VmRSS"): 41, ("pr", "VmSwap"): 42, ("mi", "MemTotal"): 61, ("mi", "MemAvailable"): 62,
                ("mi", "SwapTotal"): 63, ("mi", "SwapFree"): 64, ("psi", "mem_some"): 71, ("psi", "mem_full"): 72,
                ("psi", "io_some"): 73, ("psi", "io_full"): 74, ("psi", "cgmem_some"): 51, ("psi", "cgmem_full"): 52,
                ("led", "seq"): 81}
        ck("collector exit code", p.returncode, 0)
        ck("collector sample values", got, want)
        ck("collector shape", (len(d["samples"]), d["ended"], len(d["sar"]["W"]), len(d["sar"]["B"]), sorted(d["container"]),
                               d["begin"].get("n"), d["begin"].get("interval")), (2, True, 1, 1, ["after", "before"], "2", "1"))
        # the sample time needs GNU date (%N); macOS date prints a literal N, which the tool must count as unreadable time
        t = [s["t_ns"] for s in d["samples"]]
        ck("collector sample times", all(x is None for x in t) or (None not in t and 10 ** 9 <= t[1] - t[0] < 60 * 10 ** 9), True)
        ck("collector unreadable lines", d["unreadable"], 0)
        ck("collector writes nothing in the tree", sorted(os.listdir(root)), ["proc", "sa", "seq", "sys"])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


for fn in (t_base, t_values, t_bounds, t_unknown, t_overall, t_parse, t_reconcile, t_render, t_cli):
    section(fn)
print("checks=%d failed=%d" % (COUNT, FAILS))
sys.exit(1 if FAILS else 0)
