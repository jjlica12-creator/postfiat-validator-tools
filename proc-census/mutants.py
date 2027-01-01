#!/usr/bin/env python3
"""Mutation run of proc-census: each entry changes one place in a copy of a tool
file; the self-test must then fail. Use: python3 mutants.py    Exit 0 when every
mutant is killed. A mutant whose text is not found exactly `count` times is
reported as NOTAPPLIED and counts as a failure of this script. One self-test
runs at a time; the copies live in a temporary folder that is removed."""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = ("proccensus.py", "host-collect.py", "recount.awk", "compare.sh")
A, C, R = "proccensus.py", "host-collect.py", "recount.awk"
# file, text, replacement, which occurrence (1-based; 0 = the only one)
M = [
    (A, 'PCT_LIMIT = 5.0', 'PCT_LIMIT = 5.05', 0),
    (A, 'PCT_LIMIT = 5.0', 'PCT_LIMIT = 4.97', 0),
    (A, 'return int(v) if v is not None and v.isdigit() else None', 'return int(v) if v is not None and v.isdigit() else 0', 0),
    (A, 'return None if x is None or y is None else x + y', 'return None if x is None or y is None else x', 0),
    (A, 'return None if x is None or y is None else x + y', 'return None if x is None or y is None else y', 0),
    (A, 'return None if a is None or b is None else a - b', 'return None if a is None or b is None else a + b', 0),
    (A, 'if i is None or i in D["procs"]:', 'if i is None:', 0),
    (A, 'p["comm"] = d.get("comm", "?")', 'pass', 0),
    (A, 'p["ends"] += 1', 'p["ends"] = 1', 0),
    (A, 'elif tag == "g":', 'elif tag == "G":', 0),
    (A, 'pre = a.get("pre") == "1"', 'pre = False', 0),
    (A, 'pre = a.get("pre") == "1"', 'pre = True', 0),
    (A, '("cpu", "utime", "stime")', '("cpu", "utime", "utime")', 0),
    (A, '("flt", "minflt", "majflt")', '("flt", "minflt", "minflt")', 0),
    (A, '("ccpu", "cutime", "cstime")', '("ccpu", "cutime", "cutime")', 0),
    (A, '("cflt", "cminflt", "cmajflt")', '("cflt", "cminflt", "cminflt")', 0),
    (A, 'first = add(a, x, y) if pre else 0', 'first = 0', 0),
    (A, 'r[key] = sub(last, first)', 'r[key] = last', 0),
    (A, 'r["maj"] = sub(num(e, "majflt"), num(a, "majflt") if pre else 0)', 'r["maj"] = sub(num(e, "minflt"), num(a, "minflt") if pre else 0)', 0),
    (A, 'if e is not None and p["kind"] == "-" and not pre and tick is not None:', 'if e is not None and not pre and tick is not None:', 0),
    (A, 'if e is not None and p["kind"] == "-" and not pre and tick is not None:', 'if e is not None and p["kind"] == "-" and tick is not None:', 0),
    (A, 'age = sub(num(a, "up"), num(a, "start"))', 'age = 0', 0),
    (A, 'r["lo"] = age * tick + (rd - t) / 1e6', 'r["lo"] = age * tick + (te - t) / 1e6', 0),
    (A, 'r["lo"] = age * tick + (rd - t) / 1e6', 'r["lo"] = (rd - t) / 1e6', 0),
    (A, 'r["hi"] = age * tick + (te - t) / 1e6', 'r["hi"] = age * tick + (rd - t) / 1e6', 0),
    (A, 'r["hi"] = age * tick + (te - t) / 1e6', 'r["hi"] = age + (te - t) / 1e6', 0),
    (A, 'tick = 1000.0 / hz if hz else None', 'tick = 100.0 / hz if hz else None', 0),
    (A, 'two = len(C) >= 2 and C[0] is not None and C[-1] is not None', 'two = len(C) >= 1 and C[0] is not None and C[-1] is not None', 0),
    (A, 'elapsed = (t1 - t0) / 1e9', 'elapsed = (t1 - t0) / 1e6', 0),
    (A, 'started = [i for i in D["order"] if not F[i]["pre"]]', 'started = [i for i in D["order"]]', 0),
    (A, 'ended = [i for i in D["order"] if D["procs"][i]["kind"] == "-"]', 'ended = [i for i in D["order"] if D["procs"][i]["kind"] is not None]', 0),
    (A, 'alive = [i for i in D["order"] if D["procs"][i]["kind"] == "="]', 'alive = [i for i in D["order"] if D["procs"][i]["kind"] != "-"]', 0),
    (A, 'names.setdefault(D["procs"][i]["comm"], [])', 'names.setdefault(D["procs"][i]["plus"].get("comm"), [])', 0),
    (A, 'f(len(st) * 60.0 / elapsed if elapsed else None, "%.3f")', 'f(len(ids) * 60.0 / elapsed if elapsed else None, "%.3f")', 0),
    (A, 'f(len(st) * 60.0 / elapsed if elapsed else None, "%.3f")', 'f(len(st) / elapsed if elapsed else None, "%.3f")', 0),
    (A, 'f(min(pl) if pl else None), f(max(pl) if pl else None)', 'f(max(pl) if pl else None), f(max(pl) if pl else None)', 0),
    (A, 'f(min(pl) if pl else None), f(max(pl) if pl else None)', 'f(min(pl) if pl else None), f(min(pl) if pl else None)', 0),
    (A, 'f(min(los) if los else None, "%.1f")', 'f(max(los) if los else None, "%.1f")', 0),
    (A, 'his[(len(his) - 1) // 2]', 'his[len(his) // 2]', 0),
    (A, 'his[(len(his) - 1) // 2]', 'his[0]', 0),
    (A, 'f(his[-1] if his else None, "%.1f")', 'f(his[0] if his else None, "%.1f")', 0),
    (A, 'k = (a.get("prel", "?"), a.get("pcomm", "?"))', 'k = (a.get("prel", "?"), "?")', 0),
    (A, 'lastiv = i == len(C) - 2', 'lastiv = False', 0),
    (A, 'and F[k]["t"] >= ta and (F[k]["t"] < tb or lastiv)]', 'and F[k]["t"] > ta and (F[k]["t"] < tb or lastiv)]', 0),
    (A, 'and F[k]["t"] >= ta and (F[k]["t"] < tb or lastiv)]', 'and F[k]["t"] >= ta and (F[k]["t"] <= tb or lastiv)]', 0),
    (A, 'cg_c, nd_c = usec_ms(d_c(i, i + 1, "usage_usec")), ms(d_n(N, i, i + 1, "utime", "stime"))', 'cg_c, nd_c = usec_ms(d_c(i, i + 1, "user_usec")), ms(d_n(N, i, i + 1, "utime", "stime"))', 0),
    (A, 'cg_f, nd_f = d_c(i, i + 1, "pgfault"), d_n(N, i, i + 1, "minflt", "majflt")', 'cg_f, nd_f = d_c(i, i + 1, "pgfault"), d_n(N, i, i + 1, "minflt", "minflt")', 0),
    (A, 'rem_c = sub(sub(cg_c, nd_c), ms(s_cpu))', 'rem_c = sub(cg_c, nd_c)', 0),
    (A, 'rem_f = sub(sub(cg_f, nd_f), s_flt)', 'rem_f = sub(cg_f, nd_f)', 0),
    (A, 'if rem_f is None or rem_c is None:', 'if rem_f is None:', 0),
    (A, 'if rem_f is None or rem_c is None:', 'if rem_c is None:', 0),
    (A, 'elif not ids:', 'elif ids:', 0),
    (A, 'busy_per.append(rem_f / float(len(ids)))', 'busy_per.append(rem_f / 1.0)', 0),
    (A, 'o_cpu = None if None in allcpu else ms(sum(allcpu))', 'o_cpu = ms(sum(x for x in allcpu if x is not None))', 0),
    (A, 'o_flt = None if None in allflt else sum(allflt)', 'o_flt = sum(x for x in allflt if x is not None)', 0),
    (A, 'cg_c = usec_ms(d_c(0, last, "usage_usec")) if two else None', 'cg_c = usec_ms(d_c(0, last, "system_usec")) if two else None', 0),
    (A, 'cg_c = usec_ms(d_c(0, last, "usage_usec")) if two else None', 'cg_c = usec_ms(d_c(0, 1, "usage_usec")) if two else None', 0),
    (A, 'nd_c = ms(d_n(N, 0, last, "utime", "stime")) if two and len(N) == len(C) else None', 'nd_c = ms(d_n(N, 0, last, "utime", "utime")) if two and len(N) == len(C) else None', 0),
    (A, 'cg_f = d_c(0, last, "pgfault") if two else None', 'cg_f = d_c(0, last, "pgmajfault") if two else None', 0),
    (A, 'nd_f = d_n(N, 0, last, "minflt", "majflt") if two and len(N) == len(C) else None', 'nd_f = d_n(N, 0, last, "minflt", "cminflt") if two and len(N) == len(C) else None', 0),
    (A, 'cg_m = d_c(0, last, "pgmajfault") if two else None', 'cg_m = d_c(0, last, "pgfault") if two else None', 0),
    (A, 'rem_c, rem_f, rem_m = sub(sub(cg_c, nd_c), o_cpu), sub(sub(cg_f, nd_f), o_flt), sub(sub(cg_m, nd_m), o_maj)', 'rem_c, rem_f, rem_m = sub(cg_c, nd_c), sub(sub(cg_f, nd_f), o_flt), sub(sub(cg_m, nd_m), o_maj)', 0),
    (A, 'rem_c, rem_f, rem_m = sub(sub(cg_c, nd_c), o_cpu), sub(sub(cg_f, nd_f), o_flt), sub(sub(cg_m, nd_m), o_maj)', 'rem_c, rem_f, rem_m = sub(sub(cg_c, nd_c), o_cpu), sub(cg_f, nd_f), sub(sub(cg_m, nd_m), o_maj)', 0),
    (A, 'rem_c, rem_f, rem_m = sub(sub(cg_c, nd_c), o_cpu), sub(sub(cg_f, nd_f), o_flt), sub(sub(cg_m, nd_m), o_maj)', 'rem_c, rem_f, rem_m = sub(sub(cg_c, nd_c), o_cpu), sub(sub(cg_f, nd_f), o_flt), sub(cg_m, nd_m)', 0),
    (A, 'return None if r is None or not total else r * 100.0 / total', 'return None if r is None or not total else r * 100.0 / (total + 1)', 0),
    (A, 'sh_c = d_n(H, 0, last, "cutime", "cstime") if two and len(H) == len(C) else None', 'sh_c = d_n(H, 0, last, "utime", "stime") if two and len(H) == len(C) else None', 0),
    (A, 'sh_f = d_n(H, 0, last, "cminflt", "cmajflt") if two and len(H) == len(C) else None', 'sh_f = d_n(H, 0, last, "minflt", "majflt") if two and len(H) == len(C) else None', 0),
    (A, 'sh_f = d_n(H, 0, last, "cminflt", "cmajflt") if two and len(H) == len(C) else None', 'sh_f = d_n(H, 0, last, "cminflt", "cminflt") if two and len(H) == len(C) else None', 0),
    (A, 'f(None if None in cc else ms(sum(cc)), "%.3f")', 'f(None if None in cc else ms(sum(cc[:1])), "%.3f")', 0),
    (A, 'f(None if None in cf else sum(cf))', 'f(None if None in cf else sum(cf[:1]))', 0),
    (A, 'outs = [i for i in ended if D["procs"][i]["plus"].get("prel") == "out" and not F[i]["pre"]]', 'outs = [i for i in ended if not F[i]["pre"]]', 0),
    (A, 'outs = [i for i in ended if D["procs"][i]["plus"].get("prel") == "out" and not F[i]["pre"]]', 'outs = [i for i in D["order"] if D["procs"][i]["plus"].get("prel") == "out" and not F[i]["pre"]]', 0),
    (A, 'single = len([i for i in ended if F[i]["polls"] == 1])', 'single = len([i for i in ended if F[i]["polls"] <= 3])', 0),
    (A, 'sflt = [F[i]["flt"] for i in started if F[i]["flt"] is not None]', 'sflt = [F[i]["flt"] for i in D["order"] if F[i]["flt"] is not None]', 0),
    (A, 'smallest = min(sflt) if sflt else None', 'smallest = max(sflt) if sflt else None', 0),
    (A, 'f(max(quiet_rem_f) if quiet_rem_f else None), f(max(quiet_rem_c) if quiet_rem_c else None, "%.3f")', 'f(min(quiet_rem_f) if quiet_rem_f else None), f(min(quiet_rem_c) if quiet_rem_c else None, "%.3f")', 0),
    (A, 'f(min(busy_per) if busy_per else None, "%.1f"), f(max(busy_per) if busy_per else None, "%.1f")', 'f(max(busy_per) if busy_per else None, "%.1f"), f(max(busy_per) if busy_per else None, "%.1f")', 0),
    (A, 'f(min(busy_per) if busy_per else None, "%.1f"), f(max(busy_per) if busy_per else None, "%.1f")', 'f(min(busy_per) if busy_per else None, "%.1f"), f(min(busy_per) if busy_per else None, "%.1f")', 0),
    (A, 'f(d_c(0, last, "forks") if two else None), f(min(pids) if pids else None), f(max(pids) if pids else None)', 'f(d_c(0, last, "forks") if two else None), f(max(pids) if pids else None), f(max(pids) if pids else None)', 0),
    (A, 'f(pk0), f(pk1), f(min(thr) if thr else None), f(max(thr) if thr else None)', 'f(pk0), f(pk1), f(min(thr) if thr else None), f(min(thr) if thr else None)', 0),
    (A, 'if not b or not a or "missing" in (b, a) or not D["end"]:', 'if not b or not a or "missing" in (b, a):', 0),
    (A, 'if not b or not a or "missing" in (b, a) or not D["end"]:', 'if not b or not a or not D["end"]:', 0),
    (A, 'if not b or not a or "missing" in (b, a) or not D["end"]:', 'if not b or "missing" in (b, a) or not D["end"]:', 0),
    (A, 'elif b == a:', 'elif b[:20] == a[:20]:', 0),
    (A, 'elif b == a:', 'elif b[-5:] == a[-5:]:', 0),
    (A, 'elif num(P, "late") == 0 and num(P, "read_errors") == 0:', 'elif num(P, "late") == 0:', 0),
    (A, 'elif num(P, "late") == 0 and num(P, "read_errors") == 0:', 'elif num(P, "read_errors") == 0:', 0),
    (A, 'if P is None and not D["order"]:', 'if P is None:', 0),
    (A, 'elif D["bad"] or any(D["procs"][i]["ends"] != 1 for i in D["order"]):', 'elif any(D["procs"][i]["ends"] != 1 for i in D["order"]):', 0),
    (A, 'elif D["bad"] or any(D["procs"][i]["ends"] != 1 for i in D["order"]):', 'elif D["bad"] or any(D["procs"][i]["ends"] < 1 for i in D["order"]):', 0),
    (A, 'elif D["bad"] or any(D["procs"][i]["ends"] != 1 for i in D["order"]):', 'elif D["bad"] or any(D["procs"][i]["ends"] > 1 for i in D["order"]):', 0),
    (A, 'grade(checks, "cpu_recon", "OK" if p is not None and abs(p) <= PCT_LIMIT else "WARN",', 'grade(checks, "cpu_recon", "OK" if p is not None and p <= PCT_LIMIT else "WARN",', 0),
    (A, 'grade(checks, "fault_recon", "OK" if p is not None and abs(p) <= PCT_LIMIT else "WARN",', 'grade(checks, "fault_recon", "OK" if p is not None and p <= PCT_LIMIT else "WARN",', 0),
    (A, 'grade(checks, "fault_recon", "OK" if p is not None and abs(p) <= PCT_LIMIT else "WARN",', 'grade(checks, "fault_recon", "OK" if p is not None and abs(p) >= -PCT_LIMIT and p > -PCT_LIMIT and p <= 99 else "WARN",', 0),
    (A, 'if not minutes_known or not quiet_rem_f or smallest is None:', 'if not quiet_rem_f or smallest is None:', 0),
    (A, 'if not minutes_known or not quiet_rem_f or smallest is None:', 'if not minutes_known or smallest is None:', 0),
    (A, 'elif max(quiet_rem_f) < smallest:', 'elif max(quiet_rem_f) <= smallest:', 0),
    (A, 'if sh_f is None or so_f is None:', 'if sh_f is None:', 0),
    (A, 'elif so_f <= sh_f:', 'elif so_f < sh_f:', 0),
    (A, 'elif so_f <= sh_f:', 'elif so_f <= sh_f + 1:', 0),
    (A, 'elif pk0 == pk1:', 'elif pk0 <= pk1:', 0),
    (A, 'if ORDER[g] > ORDER[worst]:', 'if ORDER[g] < ORDER[worst]:', 0),
    (A, 'ORDER = {"OK": 0, "WARN": 1, "UNKNOWN": 2, "FAIL": 3}', 'ORDER = {"OK": 0, "WARN": 2, "UNKNOWN": 1, "FAIL": 3}', 0),
    (A, 'return {"OK": 0, "WARN": 0, "FAIL": 1, "UNKNOWN": 2}[worst]', 'return {"OK": 0, "WARN": 0, "FAIL": 1, "UNKNOWN": 0}[worst]', 0),
    (A, 'if len(argv) != 2:', 'if len(argv) > 2:', 0),
    # collector
    (C, 'c.isascii() and c.isalnum()) or c in OK_CHARS', 'c.isascii() and c.isalnum()) or c in OK_CHARS + " "', 0),
    (C, 'c.isascii() and c.isalnum()) or c in OK_CHARS', 'c.isascii() and c.isalnum()) or c in OK_CHARS + "=;"', 0),
    (C, 'for c in s) or "?"', 'for c in s)', 0),
    (C, 'b = text.rfind(")")', 'b = text.find(")")', 0),
    (C, 'if len(r) < 20:', 'if len(r) < 2:', 0),
    (C, '("minflt", 7), ("cminflt", 8)', '("minflt", 8), ("cminflt", 7)', 0),
    (C, '("utime", 11), ("stime", 12)', '("utime", 12), ("stime", 11)', 0),
    (C, '("cutime", 13), ("cstime", 14)', '("cutime", 14), ("cstime", 13)', 0),
    (C, '("majflt", 9), ("cmajflt", 10)', '("majflt", 10), ("cmajflt", 9)', 0),
    (C, 'if line.startswith("0::"):', 'if line.startswith("0::") or line.startswith("12:"):', 0),
    (C, 'if not node.isdigit() or cg is None:', 'if not node.isdigit():', 0),
    (C, 'shim = int(sf[1][1]) if sf else 0', 'shim = node', 0),
    (C, 'return t.strip() if t is not None and t.strip() else "-"', 'return t.strip() if t is not None and t.strip() else "0"', 0),
    (C, 'mem.get("pgfault", "-"), mem.get("pgmajfault", "-")', 'mem.get("pgmajfault", "-"), mem.get("pgfault", "-")', 0),
    (C, 'w("%s t_ns=%d missing" % (tag, h.now_ns()))', 'pass', 0),
    (C, 's[1][17], clean(s[0])', 's[1][16], clean(s[0])', 0),
    (C, 'return "-" if t is None else str(t.count("\\0"))', 'return "-" if t is None else t.replace("\\0", ",")', 0),
    (C, 'return "-" if t is None else str(t.count("\\0"))', 'return "-" if t is None else str(len(t))', 0),
    (C, 'if gap > 2 * poll:', 'if gap >= 2 * poll:', 0),
    (C, 'if gap > 2 * poll:', 'if gap > poll:', 0),
    (C, 'maxgap = max(maxgap, gap)', 'maxgap = gap', 0),
    (C, 'final = m >= duration', 'final = m > duration', 0),
    (C, 'if final or m >= next_c:', 'if m >= next_c:', 0),
    (C, 'next_c += every', 'next_c += 2 * every', 0),
    (C, 'errs += 1', 'errs += 2', 0),
    (C, 'if pid == node:\n                    continue', 'if pid == -1:\n                    continue', 0),
    (C, 'gone += 1', 'gone += 0', 0),
    (C, 'w("g t_ns=%d pid=%d" % (now, pid))', 'pass', 0),
    (C, 'key = (pid, r[19])', 'key = (pid, 0)', 0),
    (C, 'key = (pid, r[19])', 'key = (0, r[19])', 0),
    (C, 'rel = "node" if ppid == node else ("in" if ppid in pids else "out")', 'rel = "node" if ppid == node else "out"', 0),
    (C, 'rel = "node" if ppid == node else ("in" if ppid in pids else "out")', 'rel = "in" if ppid in pids else "out"', 0),
    (C, 'up = str(round(float(up.split()[0]) * hz)) if up else "-"', 'up = str(round(float(up.split()[1]) * hz)) if up else "-"', 0),
    (C, '1 if polls == 1 else 0, vals(r)))', '0, vals(r)))', 0),
    (C, '1 if polls == 1 else 0, vals(r)))', '1 if polls == 1 else 0, vals(r[1:] + r[:1])))', 0),
    (C, 'elif comm != rec["comm"]:', 'elif False:', 0),
    (C, 'rec["comm"] = comm\n                    w("x', 'w("x', 0),
    (C, 'w("x t_ns=%d id=%d comm=%s argc=%s" % (now, rec["id"], comm, argc(pid)))', 'w("x t_ns=%d id=%d comm=%s argc=%s" % (now, rec["id"], comm, h.read("/proc/%d/cmdline" % pid)))', 0),
    (C, 'rec["polls"] += 1', 'rec["polls"] = 1', 0),
    (C, 'rec["vals"] = vals(r)', 'rec.setdefault("vals", vals(r))', 0),
    (C, 'rec["read"] = now', 'rec.setdefault("read", now)', 0),
    (C, 'if rec["alive"] and key not in live:', 'if key not in live:', 0),
    (C, 'rec["alive"] = False', 'pass', 0),
    (C, 'if final:\n            break', 'if final or polls > 15:\n            break', 0),
    (C, 'target = (int((h.mono() - t0) / poll) + 1) * poll', 'target = (int((h.mono() - t0) / poll) + 2) * poll', 0),
    (C, 'if rec["alive"]:\n            w("= ', 'if True:\n            w("= ', 0),
    (C, 'w("@container after " + h.state())', 'pass', 0),
    (C, 'w("@end")\n\n\ndef main', 'pass\n\n\ndef main', 0),
    # awk recount
    (R, 'tick = 1000 / kv("hz")', 'tick = 100 / kv("hz")', 0),
    (R, 'ncpu[nn] = kv("utime") + kv("stime")', 'ncpu[nn] = kv("utime")', 0),
    (R, 'hf[nh] = kv("cminflt") + kv("cmajflt")', 'hf[nh] = kv("cminflt")', 0),
    (R, '$1 == "x" { comm[kv("id")] = kv("comm") }', '', 0),
    (R, 'if (pre[id] == 1) { npre++;', 'if (pre[id] == 1) {', 0),
    (R, 'flt[id] = kv("minflt") + kv("majflt") - b_flt[id]', 'flt[id] = kv("minflt") + kv("majflt")', 0),
    (R, 'if ($1 == "-") nended++; else nalive++', 'nended++', 0),
    (R, 'if (pre[id] == 0 && t[id] >= ct[i] && (t[id] < ct[i + 1] || i == nc - 1))', 'if (t[id] >= ct[i] && (t[id] < ct[i + 1] || i == nc - 1))', 0),
    (R, 'if (kind[id] == "-" && rel[id] == "out" && pre[id] == 0)', 'if (rel[id] == "out" && pre[id] == 0)', 0),
    (R, 'if (st == 0) { nq++;', 'if (st != 0) { nq++;', 0),
    (R, 'rf = pf[i + 1] - pf[i] - (nflt[i + 1] - nflt[i]) - sf', 'rf = pf[i + 1] - pf[i] - (nflt[i + 1] - nflt[i])', 0),
    (R, 'cg = (us[nc] - us[1]) / 1000', 'cg = (us[nc] - us[2]) / 1000', 0),
    (R, 'if (small < 0 || flt[id] < small) small = flt[id]', 'if (small < 0 || flt[id] > small) small = flt[id]', 0),
]


def main():
    tmp = tempfile.mkdtemp(prefix="proccensus-mut.")
    killed = survived = notapplied = 0
    try:
        for n, (fn, old, new, which) in enumerate(M, 1):
            for x in FILES:
                shutil.copy(os.path.join(HERE, x), os.path.join(tmp, x))
            with open(os.path.join(HERE, fn)) as fh:
                src = fh.read()
            label = "%3d %s: %s -> %s" % (n, fn, " ".join(old.split())[:60], " ".join(new.split())[:50] or "(removed)")
            if src.count(old) != (1 if which == 0 else max(which, 2)) and not (which and src.count(old) >= which):
                notapplied += 1
                print("NOTAPPLIED " + label)
                continue
            if which == 0:
                src = src.replace(old, new)
            else:
                parts = src.split(old)
                src = old.join(parts[:which]) + new + old.join(parts[which:])
            with open(os.path.join(tmp, fn), "w") as fh:
                fh.write(src)
            try:
                r = subprocess.run([sys.executable, os.path.join(HERE, "selftest.py")], capture_output=True, text=True,
                                   timeout=120, env=dict(os.environ, PROC_CENSUS_DIR=tmp))
                dead = r.returncode != 0
                how = "%d test lines failed" % r.stdout.count("\nFAIL ") if r.stdout.strip().endswith("failed") else "the self-test stopped with an error"
            except subprocess.TimeoutExpired:
                dead, how = True, "the self-test ran into its 120 s limit"
            if dead:
                killed += 1
                print("KILLED     %s  (%s)" % (label, how))
            else:
                survived += 1
                print("SURVIVED   " + label)
    finally:
        if tmp and os.path.isdir(tmp) and os.path.basename(tmp).startswith("proccensus-mut."):
            shutil.rmtree(tmp)
    print("mutants=%d killed=%d survived=%d notapplied=%d" % (len(M), killed, survived, notapplied))
    return 0 if killed == len(M) else 1


if __name__ == "__main__":
    sys.exit(main())
