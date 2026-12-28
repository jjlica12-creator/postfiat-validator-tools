#!/usr/bin/env python3
"""Error injection for threadcpu.py and host-collect.sh: each entry makes one
small change in a copy; the self-test must then fail (the mutant is "killed").
Use: python3 mutants.py     Exit 0 when every mutant is killed."""
import os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PY, SH = "threadcpu.py", "host-collect.sh"
M = [  # file, text (must occur exactly once), replacement
    (PY, 'elif w[0] == "p" and len(w) == 5:', 'elif w[0] == "p" and len(w) >= 4:'),
    (PY, 'elif w[0] == "gone" and len(w) == 2:', 'elif w[0] == "gone":'),
    (PY, 'd["gone"] += 1', 'd["gone"] += 0'),
    (PY, 'len(w) >= 11', 'len(w) >= 10'),
    (PY, 'if key in cur["threads"] or min(vals) < 0:', 'if min(vals) < 0:'),
    (PY, 'if key in cur["threads"] or min(vals) < 0:', 'if key in cur["threads"]:'),
    (PY, '" ".join(w[10:]))', 'w[10])'),
    (PY, '        if not line.strip():\n            continue\n', ''),
    (PY, 'cur["led"] = int(w[1]) if len(w) == 2 else None', 'cur["led"] = int(w[1]) if len(w) == 2 else 0'),
    (PY, 'names.count(n) > names.count(best)', 'names.count(n) >= names.count(best)'),
    (PY, 'names.count(n) > names.count(best)', 'names.count(n) < names.count(best)'),
    (PY, 'if not d["end"] or len(S) != want or d["unreadable"]:', 'if len(S) != want or d["unreadable"]:'),
    (PY, 'if not d["end"] or len(S) != want or d["unreadable"]:', 'if not d["end"] or d["unreadable"]:'),
    (PY, 'if not d["end"] or len(S) != want or d["unreadable"]:', 'if not d["end"] or len(S) != want:'),
    (PY, 'if not S or r["tck"] <= 0 or any(', 'if not S or r["tck"] < 0 or any('),
    (PY, 's["p"] is None or s["q"] is None for s in S', 's["q"] is None for s in S'),
    (PY, 's["p"] is None or s["q"] is None for s in S', 's["p"] is None for s in S'),
    (PY, 'if d["before"] is None or d["before"] != d["after"] or', 'if d["before"] != d["after"] or'),
    (PY, 'if d["before"] is None or d["before"] != d["after"] or', 'if d["before"] is None or'),
    (PY, 'or len({s["p"][3] for s in S}) != 1:', 'or False:'),
    (PY, 'if r["elapsed_ns"] <= 0:', 'if r["elapsed_ns"] < 0:'),
    (PY, 'r["elapsed_ns"] = last["t_ns"] - first["t_ns"]', 'r["elapsed_ns"] = last["q"][3] - first["t_ns"]'),
    (PY, 'if None not in (first["led"], last["led"]) else None', 'if last["led"] is not None else None'),
    (PY, 'if y < x)', 'if y <= x)'),
    (PY, 'in_first, in_last = k in first["threads"], k in last["threads"]', 'in_last, in_first = k in first["threads"], k in last["threads"]'),
    (PY, 'base = seen[0][1][0] if in_first else (0,) * 7', 'base = seen[0][1][0]'),
    (PY, 'base = seen[0][1][0] if in_first else (0,) * 7', 'base = (0,) * 7'),
    (PY, 'zip(base, seen[-1][1][0])', 'zip(base, last["threads"].get(k, seen[0][1])[0])'),
    (PY, 'elif j == seen[0][0]:', 'elif True:'),
    (PY, 'was = (0,) * 7  # first sighting', 'was = now  # first sighting'),
    (PY, 'if dt > 0:', 'if True:'),
    (PY, 'peak = max(peak, ', 'peak = min(peak, '),
    (PY, '(now[0] + now[1] - was[0] - was[1])', '(now[0] - was[0])'),
    (PY, '(now[0] + now[1] - was[0] - was[1])', '(now[1] - was[1])'),
    (PY, 'dt = S[j]["t_ns"] - S[j - 1]["t_ns"]', 'dt = r["elapsed_ns"]'),
    (PY, '(False, True): "born",', '(False, True): "exited",'),
    (PY, '(True, False): "exited", (False, False): "transient"', '(True, False): "transient", (False, False): "exited"'),
    (PY, '"names": len(set(names)),', '"names": len(names),'),
    (PY, '"cpu": delta["utime"] + delta["stime"]}', '"cpu": delta["utime"]}'),
    (PY, '"samples": len(seen),', '"samples": len(S),'),
    (PY, 'key=lambda t: (-t["cpu"], t["tid"], t["start"])', 'key=lambda t: (t["cpu"], t["tid"], t["start"])'),
    (PY, 'key=lambda t: (-t["cpu"], t["tid"], t["start"])', 'key=lambda t: (-t["cpu"], -t["tid"], t["start"])'),
    (PY, 'key=lambda kv: (-kv[1]["cpu"], kv[0])', 'key=lambda kv: (kv[1]["cpu"], kv[0])'),
    (PY, 'key=lambda kv: (-kv[1]["cpu"], kv[0])', 'key=lambda kv: -kv[1]["cpu"]'),
    (PY, 'g["threads"] += 1', 'g["threads"] = 1'),
    (PY, 'groups.setdefault(t["name"],', 'groups.setdefault(str(t["tid"]) + t["name"],'),
    (PY, 'r["attributed"] = tot["utime"] + tot["stime"]', 'r["attributed"] = tot["utime"]'),
    (PY, 'r["proc_user"] = last["p"][0] - first["p"][0]', 'r["proc_user"] = last["q"][0] - first["p"][0]'),
    (PY, 'r["proc_sys"] = last["p"][1] - first["p"][1]', 'r["proc_sys"] = last["p"][1] - first["q"][1]'),
    (PY, 'r["proc"] = r["proc_user"] + r["proc_sys"]', 'r["proc"] = r["proc_user"]'),
    (PY, '(1 if r["proc_user"] < 0 or r["proc_sys"] < 0 else 0)', '(1 if r["proc_sys"] < 0 else 0)'),
    (PY, '(1 if r["proc_user"] < 0 or r["proc_sys"] < 0 else 0)', '(1 if r["proc_user"] < 0 else 0)'),
    (PY, 'r["maxthreads"] = max(', 'r["maxthreads"] = min('),
    (PY, 'for s in (first, last))', 'for s in (first,))'),
    (PY, 'for s in (first, last))', 'for s in (last,))'),
    (PY, 'for s in (first, last))', 'for s in S)'),
    (PY, 'r["tol"] = 2 * r["maxthreads"] + skew', 'r["tol"] = r["maxthreads"] + skew'),
    (PY, 'r["tol"] = 2 * r["maxthreads"] + skew', 'r["tol"] = 2 * r["maxthreads"]'),
    (PY, 'r["tol_run"] = 2 * r["maxthreads"]', 'r["tol_run"] = r["maxthreads"]'),
    (PY, 'r["tol_run"] = 2 * r["maxthreads"]', 'r["tol_run"] = r["tol"] + 1'),
    (PY, 'r["unattributed"] = r["proc"] - r["attributed"]', 'r["unattributed"] = r["attributed"] - r["proc"]'),
    (PY, 'in ("exited", "transient")) + d["gone"]', 'in ("exited", "transient"))'),
    (PY, 'in ("exited", "transient")) + d["gone"]', 'in ("exited",)) + d["gone"]'),
    (PY, 'in ("exited", "transient")) + d["gone"]', 'in ("transient",)) + d["gone"]'),
    (PY, 'if t["names"] > 1)', 'if t["names"] > 0)'),
    (PY, 'if abs(r["unattributed"]) <= r["tol"]:', 'if abs(r["unattributed"]) < r["tol"]:'),
    (PY, 'if abs(r["unattributed"]) <= r["tol"]:', 'if r["unattributed"] <= r["tol"]:'),
    (PY, 'elif r["unattributed"] > 0 and r["ended"] > 0:', 'elif r["ended"] > 0:'),
    (PY, 'elif r["unattributed"] > 0 and r["ended"] > 0:', 'elif r["unattributed"] > 0:'),
    (PY, 'tot["run_ns"] * r["tck"] / 1e9 - r["attributed"]', 'tot["run_ns"] * r["tck"] / 1e9 - r["proc"]'),
    (PY, 'tot["run_ns"] * r["tck"] / 1e9 - r["attributed"]', 'tot["wait_ns"] * r["tck"] / 1e9 - r["attributed"]'),
    (PY, 'if abs(r["run_diff"]) <= r["tol_run"] else "OFF"', 'if abs(r["run_diff"]) < r["tol_run"] else "OFF"'),
    (PY, 'if abs(r["run_diff"]) <= r["tol_run"] else "OFF"', 'if r["run_diff"] <= r["tol_run"] else "OFF"'),
    (PY, 'sec(r["proc"]), pct(r["proc"] / tck, el),', 'sec(r["proc"]), pct(r["proc"] / tck, el * r["cpus"]),'),
    (PY, '        pct(r["proc"] / tck, el * r["cpus"]),\n', '        pct(r["proc"] / tck, el),\n'),
    (PY, '"%.1f" % (r["proc"] / tck * 1000 / r["ledgers"]) if r["ledgers"] else "n/a"', '"%.1f" % (r["attributed"] / tck * 1000 / r["ledgers"]) if r["ledgers"] else "n/a"'),
    (PY, 'sec(t["utime"]), sec(t["stime"]), sec(r["attributed"]), ns(t["run_ns"]), ns(t["wait_ns"]),', 'sec(t["stime"]), sec(t["utime"]), sec(r["attributed"]), ns(t["run_ns"]), ns(t["wait_ns"]),'),
    (PY, 'pct(t["wait_ns"], t["run_ns"] + t["wait_ns"]), t["slices"], t["vol"], t["invol"]))', 'pct(t["wait_ns"], t["run_ns"]), t["slices"], t["vol"], t["invol"]))'),
    (PY, 'pct(t["wait_ns"], t["run_ns"] + t["wait_ns"]), t["slices"], t["vol"], t["invol"]))', 'pct(t["wait_ns"], t["run_ns"] + t["wait_ns"]), t["slices"], t["invol"], t["vol"]))'),
    (PY, 'sec(x["cpu"]), pct(x["cpu"], r["attributed"]), pct(x["cpu"] / tck, el), x["peak"],', 'sec(x["cpu"]), pct(x["cpu"], r["proc"]), pct(x["cpu"] / tck, el), x["peak"],'),
    (PY, 'ns(x["run_ns"]), ns(x["wait_ns"]), pct(x["wait_ns"], x["run_ns"] + x["wait_ns"]),', 'ns(x["wait_ns"]), ns(x["run_ns"]), pct(x["wait_ns"], x["run_ns"] + x["wait_ns"]),'),
    (PY, 'ns(x["run_ns"]), ns(x["wait_ns"]), pct(x["wait_ns"], x["run_ns"] + x["wait_ns"]),', 'ns(x["run_ns"]), ns(x["wait_ns"]), pct(x["run_ns"], x["run_ns"] + x["wait_ns"]),'),
    (PY, 'x["slices"], x["vol"], x["invol"], x["names"], x["name"]))', 'x["vol"], x["slices"], x["invol"], x["names"], x["name"]))'),
    (PY, 'pct(g["cpu"], r["attributed"]), ns(g["run_ns"]), ns(g["wait_ns"]),', 'pct(g["cpu"], r["attributed"]), ns(g["wait_ns"]), ns(g["run_ns"]),'),
    (PY, '"UNKNOWN" if "incomplete" in r["unknown"] else "OK")', '"OK")'),
    (PY, '"UNKNOWN" if "restarted" in r["unknown"] else "OK")', '"OK")'),
    (PY, 'check("counters_forward", r["back"], "UNKNOWN" if r["back"] else "OK")', 'check("counters_forward", r["back"], "OK")'),
    (PY, 'check("reconcile_ticks", r["unattributed"], r["g_ticks"])', 'check("reconcile_ticks", r["unattributed"], "OK")'),
    (PY, 'check("reconcile_run", "%.1f" % r["run_diff"], r["g_run"])', 'check("reconcile_run", "%.1f" % r["run_diff"], "OK")'),
    (PY, 'worst = max(grades, key=lambda g: RANK[g])', 'worst = min(grades, key=lambda g: RANK[g])'),
    (PY, '"WATCH": 1, "OFF": 2,', '"WATCH": 2, "OFF": 1,'),
    (PY, '"OFF": 2, "UNKNOWN": 3}', '"OFF": 3, "UNKNOWN": 2}'),
    (PY, '        return 64', '        return 0'),
    (PY, '    return out, RANK[worst]', '    return out, 0'),
    (SH, 'echo "t $tid ${20} ${12} ${13} $ss $vol $inv $cm"', 'echo "t $tid ${20} ${13} ${12} $ss $vol $inv $cm"'),
    (SH, 'echo "t $tid ${20} ${12} ${13} $ss $vol $inv $cm"', 'echo "t $tid ${19} ${12} ${13} $ss $vol $inv $cm"'),
    (SH, 'echo "t $tid ${20} ${12} ${13} $ss $vol $inv $cm"', 'echo "t $tid ${20} ${12} ${13} $ss $inv $vol $cm"'),
    (SH, 'echo "t $tid ${20} ${12} ${13} $ss $vol $inv $cm"', 'echo "t $tid ${20} ${14} ${15} $ss $vol $inv $cm"'),
    (SH, '    echo "p ${12} ${13} ${18} ${20}"', '    echo "p ${14} ${15} ${18} ${20}"'),
    (SH, '    echo "p ${12} ${13} ${18} ${20}"', '    echo "p ${12} ${13} ${17} ${20}"'),
    (SH, '    echo "p ${12} ${13} ${18} ${20}"', '    echo "p ${12} ${13} ${18} ${19}"'),
    (SH, '    echo "q ${12} ${13} ${18} $(date +%s%N)"', '    echo "q ${13} ${12} ${18} $(date +%s%N)"'),
    (SH, '    voluntary_ctxt_switches:) vol=$v;; nonvoluntary_ctxt_switches:) inv=$v;; esac', '    voluntary_ctxt_switches:) inv=$v;; nonvoluntary_ctxt_switches:) vol=$v;; esac'),
    (SH, '  [ -n "$vol" ] && [ -n "$inv" ] || { echo "gone $tid"; return; }', '  [ -n "$vol" ] || { echo "gone $tid"; return; }'),
    (SH, '  { read -r st < "$d/stat" && read -r ss < "$d/schedstat" && read -r cm < "$d/comm"; } 2>/dev/null ||', '  { read -r st < "$d/stat" && read -r cm < "$d/comm"; } 2>/dev/null ||'),
    (SH, '  set -- ${st##*) }          # fields', '  set -- ${st#*) }          # fields'),
    (SH, '    read -r st < "$ROOT/proc/$P/stat"; set -- ${st##*) }\n    echo "p', '    read -r st < "$ROOT/proc/$P/stat"; set -- ${st#*) }\n    echo "p'),
    (SH, '  while [ "$i" -le "$N" ]; do', '  while [ "$i" -lt "$N" ]; do'),
    (SH, '    for d in "$ROOT/proc/$P/task"/*; do thread "$d"; done', '    for d in "$ROOT/proc/$P/task"/7*; do thread "$d"; done'),
    (SH, '    echo "led $(led)"', '    echo "led 0$(led)1"'),
]


def main():
    src = {f: open(os.path.join(HERE, f)).read() for f in (PY, SH)}
    tmp = tempfile.mkdtemp(prefix="threadcpu-mutants.")
    killed = survived = 0
    try:
        for i, (f, old, new) in enumerate(M, 1):
            if src[f].count(old) != 1:
                print("ERROR mutant %d: text occurs %d times in %s: %r" % (i, src[f].count(old), f, old))
                return 2
            for g in (PY, SH):
                with open(os.path.join(tmp, g), "w") as h:
                    h.write(src[g].replace(old, new) if g == f else src[g])
            pr = subprocess.run([sys.executable, os.path.join(HERE, "selftest.py")], capture_output=True, text=True,
                                env=dict(os.environ, TOOL_DIR=tmp, PYTHONDONTWRITEBYTECODE="1"))
            fails = sum(1 for ln in pr.stdout.splitlines() if ln.startswith("FAIL"))
            how = "%d checks failed" % fails if fails else ("self-test stopped with an error" if pr.returncode else "")
            if pr.returncode:
                killed += 1
                print("killed   %3d %s: %s  (%s)" % (i, f, " ".join(old.split())[:60], how))
            else:
                survived += 1
                print("SURVIVED %3d %s: %r -> %r" % (i, f, old, new))
    finally:
        if os.path.isdir(tmp) and os.path.basename(tmp).startswith("threadcpu-mutants."):
            shutil.rmtree(tmp)
    print("mutants=%d killed=%d survived=%d" % (killed + survived, killed, survived))
    return 1 if survived else 0


if __name__ == "__main__":
    sys.exit(main())
