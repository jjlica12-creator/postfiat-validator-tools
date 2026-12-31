#!/usr/bin/env python3
"""Error injection for pagecache.py and host-collect.py: each entry makes one
small change in a copy; the self-test must then fail (the mutant is "killed").
Changes whose only effect would be a crash are left out of the list.
Use: python3 mutants.py [workers]     Exit 0 when every mutant is killed."""
import os, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
PY, SH = "pagecache.py", "host-collect.py"
M = [  # file, text (must occur exactly once), replacement
    # percentages and reading words
    (PY, 'if b <= 0 or a < 0:', 'if b <= 0:'),
    (PY, 'q = (a * 20000 + b) // (2 * b)', 'q = (a * 20000) // (2 * b)'),
    (PY, 'return "%d.%02d" % (q // 100, q % 100)', 'return "%d.%d" % (q // 100, q % 100)'),
    (PY, 'if n >= len(words) or not words[n].startswith(k + "="):', 'if n >= len(words):'),
    (PY, 'out[keys[-1]] += " " + " ".join(words[len(keys):])', 'out[keys[-1]] += ""'),
    (PY, 'return None if min(out.values()) < 0 else out', 'return out'),
    # reading the collector's text
    (PY, 'd[w[1]] = " ".join(w[2:])', 'd[w[1]] = w[2]'),
    (PY, 'elif w[0] == "@done" and len(w) == 3 and w[1] == str(cur["i"]):', 'elif w[0] == "@done" and len(w) == 3:'),
    (PY, 'if key in cur["files"] or any(key == k for k, _ in cur["x"]):', 'if key in cur["files"]:'),
    (PY, 'if rec is None and w[0] == "x" and len(w) == 6:', 'if rec is None and w[0] == "x":'),
    (PY, 'if rec is None and w[0] == "x" and len(w) == 6:', 'if False:'),
    (PY, 'if key in cur["files"] or any(key == k for k, _ in cur["x"]):', 'if any(key == k for k, _ in cur["x"]):'),
    (PY, 'if fc is not None and fc[0] == str(rec["ino"]):', 'if fc is not None:'),
    (PY, 'key = "%s/%d" % (rec["dir"], rec["ino"])', 'key = "%s/%d" % ("d", rec["ino"])'),
    (PY, 'any(s in ("fd", "map") for s in rec["src"].split("+"))', 'any(s in ("fd",) for s in rec["src"].split("+"))'),
    (PY, 'any(s in ("fd", "map") for s in rec["src"].split("+"))', 'any(s in ("map",) for s in rec["src"].split("+"))'),
    (PY, 'any(s in ("fd", "map") for s in rec["src"].split("+"))', 'all(s in ("fd", "map") for s in rec["src"].split("+"))'),
    (PY, 'cur["noscan"] += 1', 'cur["noscan"] += 0'),
    (PY, 'cur["led"] = int(w[1]) if len(w) == 2 and w[1].isdigit() else None', 'cur["led"] = int(w[1]) if len(w) == 2 and w[1].isdigit() else 0'),
    (PY, '        else:\n            d["bad"] += 1\n    return d', '        else:\n            d["bad"] += 0\n    return d'),
    (PY, '                    if rec[k] < 0:\n                            rec = None', '                    if rec[k] < -10 ** 9:\n                            rec = None'),
    # the window
    (PY, 'if not d["end"] or want < 2', 'if want < 2'),
    (PY, 'want < 2 or len(S) != want', 'want < 1 or len(S) != want'),
    (PY, '[s["i"] for s in S] != list(range(1, want + 1))', 'False'),
    (PY, 'or any(s["done"] is None for s in S):', 'or False:'),
    (PY, 'if d["before"] is None or d["before"] != d["after"]:', 'if d["before"] != d["after"]:'),
    (PY, 'if d["before"] is None or d["before"] != d["after"]:', 'if d["before"] is None:'),
    (PY, '    if d["bad"]:\n        r["core"].append("bad_lines")', '    if False:\n        r["core"].append("bad_lines")'),
    (PY, 'if page <= 0 or r["method"] != "cachestat":', 'if page <= 0:'),
    (PY, 'r["elapsed_ns"] = last["t_ns"] - first["t_ns"]', 'r["elapsed_ns"] = last["done"] - first["t_ns"]'),
    (PY, 'r["ledgers"] = (last["led"] - first["led"])', 'r["ledgers"] = (last["led"] - S[1]["led"])'),
    # sums of one sample
    (PY, 'return (size + page - 1) // page', 'return size // page'),
    (PY, 'H = sum(f["cache"] for f in s["files"].values() if f["held"])', 'H = sum(f["cache"] for f in s["files"].values())'),
    (PY, 'L = sum(f["cache"] for f in s["files"].values())', 'L = sum(f["cache"] for f in s["files"].values() if f["held"])'),
    (PY, 'F = (cg["file"] - cg["shmem"]) // page if cg', 'F = cg["file"] // page if cg'),
    (PY, 'host = (mi["Cached"] + mi["Buffers"] - mi["Shmem"]) * 1024 // page', 'host = (mi["Cached"] - mi["Shmem"]) * 1024 // page'),
    (PY, 'host = (mi["Cached"] + mi["Buffers"] - mi["Shmem"]) * 1024 // page', 'host = (mi["Cached"] + mi["Buffers"]) * 1024 // page'),
    (PY, 'host = (mi["Cached"] + mi["Buffers"] - mi["Shmem"]) * 1024 // page', 'host = (mi["Cached"] + mi["Buffers"] - mi["Shmem"]) * 1000 // page'),
    (PY, 'dirty = (cg["file_dirty"] + cg["file_writeback"]) // page', 'dirty = cg["file_dirty"] // page'),
    (PY, '"cgfile": cg["file"] // page if cg else None', '"cgfile": (cg["file"] - cg["shmem"]) // page if cg else None'),
    # per file
    (PY, 'for c, n in fr:      # lowest cached share, compared as fractions\n            if n > 0 and (low is None or c * low[1] < low[0] * n):',
         'for c, n in fr:      # lowest cached share, compared as fractions\n            if n > 0 and (low is None or c * low[1] > low[0] * n):'),
    (PY, '"first": seen[0][0], "last": seen[-1][0],', '"first": seen[0][0], "last": seen[0][0],'),
    (PY, '"first": seen[0][0], "last": seen[-1][0],', '"first": 1, "last": seen[-1][0],'),
    (PY, '"seen": len(seen),', '"seen": len(S),'),
    (PY, '"size_first": a["size"], "size_last": z["size"],', '"size_first": a["size"], "size_last": a["size"],'),
    (PY, '"pct_first": pct(a["cache"], npages(a["size"])),', '"pct_first": pct(a["cache"], npages(z["size"])),'),
    (PY, '"pct_last": pct(z["cache"], npages(z["size"])),', '"pct_last": pct(z["cache"], npages(a["size"])),'),
    (PY, '"dirty_max": max(f["dirty"] + f["writeback"] for _, f in seen),', '"dirty_max": max(f["dirty"] for _, f in seen),'),
    (PY, '"dirty_max": max(f["dirty"] + f["writeback"] for _, f in seen),', '"dirty_max": min(f["dirty"] + f["writeback"] for _, f in seen),'),
    (PY, '"evicted_first": a["evicted"], "evicted_last": z["evicted"],', '"evicted_first": a["evicted"], "evicted_last": a["evicted"],'),
    (PY, '"recent_max": max(f["recent"] for _, f in seen),', '"recent_max": min(f["recent"] for _, f in seen),'),
    (PY, '"delta": z["cache"] - a["cache"]})', '"delta": a["cache"] - z["cache"]})'),
    (PY, '"held": z["held"], "seen"', '"held": a["held"], "seen"'),
    # per role
    (PY, 'c, n = tot(s, "cache"), tot(s, "np")\n            if n > 0 and (low is None or c * low[1] < low[0] * n):',
         'c, n = tot(s, "cache"), tot(s, "np")\n            if n > 0 and (low is None or c * low[1] > low[0] * n):'),
    (PY, 'if f["role"] == role and f["held"]),', 'if f["role"] == role),'),
    (PY, 'pf, pl = tot(first, "cache"), tot(last, "cache")', 'pf, pl = tot(first, "cache"), tot(S[1], "cache")'),
    (PY, '"share_first": pct(pf, r["sums"][0]["cg"] or 0),', '"share_first": pct(pf, r["sums"][-1]["cg"] or 0),'),
    (PY, '"share_last": pct(pl, r["sums"][-1]["cg"] or 0),', '"share_last": pct(pl, r["sums"][0]["cg"] or 0),'),
    (PY, '"pages_first": pf, "pages_last": pl, "delta": pl - pf,', '"pages_first": pf, "pages_last": pl, "delta": pf - pl,'),
    # intervals
    (PY, 'or p["files"][k]["cache"] != q["files"][k]["cache"])', 'or p["files"][k]["size"] != q["files"][k]["size"])'),
    (PY, '"i": j, "ns": q["t_ns"] - p["t_ns"],', '"i": j, "ns": q["done"] - p["t_ns"],'),
    (PY, 'return "-" if None in (sp[what], sq[what]) else "%+d" % (sq[what] - sp[what])', 'return "-" if None in (sp[what], sq[what]) else "%+d" % (sp[what] - sq[what])'),
    (PY, 'else str(q["led"] - p["led"])})', 'else str(p["led"] - q["led"])})'),
    # what could not be read
    (PY, 'miss = nx + noscan + unread', 'miss = noscan + unread'),
    (PY, 'miss = nx + noscan + unread', 'miss = nx + unread'),
    (PY, 'miss = nx + noscan + unread', 'miss = nx + noscan'),
    (PY, 'noscan = sum(1 for s in S if s["scan"] is None) + sum(s["noscan"] for s in S)', 'noscan = sum(s["noscan"] for s in S)'),
    (PY, 's["scan"]["unreadable"] + s["scan"]["dir_skipped"] for s in S if s["scan"])', 's["scan"]["unreadable"] for s in S if s["scan"])'),
    (PY, 's["scan"]["unreadable"] + s["scan"]["dir_skipped"] for s in S if s["scan"])', 's["scan"]["dir_skipped"] for s in S if s["scan"])'),
    (PY, '"limit=0", "UNKNOWN" if miss else "OK"))', '"limit=0", "WARN" if miss else "OK"))'),
    (PY, '"limit=0", "UNKNOWN" if nocg else "OK"))', '"limit=0", "WARN" if nocg else "OK"))'),
    (PY, '"limit=0", "UNKNOWN" if nomi else "OK"))', '"limit=0", "WARN" if nomi else "OK"))'),
    (PY, 'nomi = sum(1 for x in r["sums"] if x["host"] is None)', 'nomi = 0'),
    # node store
    (PY, 'STORE = ("store_dat", "store_key")', 'STORE = ("store_dat",)'),
    (PY, 'STORE = ("store_dat", "store_key")', 'STORE = ("store_key",)'),
    (PY, '            low = (c, n, s["i"])', '            low = (c, n, 1)'),
    (PY, 'if n > 0 and (low is None or c * low[1] < low[0] * n):\n            low = (c, n, s["i"])', 'if n > 0 and (low is None or c * low[1] > low[0] * n):\n            low = (c, n, s["i"])'),
    (PY, '"OK" if low[0] * 100 >= LIM["store_cached_pct"] * low[1] else "WARN"))', '"OK" if low[0] * 100 > LIM["store_cached_pct"] * low[1] else "WARN"))'),
    (PY, '"store_cached_pct": 90,', '"store_cached_pct": 91,'),
    (PY, '"store_cached_pct": 90,', '"store_cached_pct": 89,'),
    (PY, 'C.append(("store_cached", "value=-", "limit=%d" % LIM["store_cached_pct"], "UNKNOWN"))', 'C.append(("store_cached", "value=-", "limit=%d" % LIM["store_cached_pct"], "OK"))'),
    # recent evictions and refaults
    (PY, 'rec = max(sum(f["recent"] for f in s["files"].values() if f["held"]) for s in S)', 'rec = max(sum(f["recent"] for f in s["files"].values()) for s in S)'),
    (PY, 'rec = max(sum(', 'rec = min(sum('),
    (PY, '"limit=0", "WARN" if rec else "OK"))', '"limit=0", "WARN" if rec > 1 else "OK"))'),
    (PY, 'dr = last["cg"]["workingset_refault_file"] - first["cg"]["workingset_refault_file"]', 'dr = last["cg"]["workingset_refault_file"] - S[1]["cg"]["workingset_refault_file"]'),
    (PY, '        if dr < 0:', '        if dr < -10 ** 9:'),
    (PY, '"OK" if dr * 10 ** 9 < LIM["refault_per_s"] * r["elapsed_ns"] else "WARN"))', '"OK" if dr * 10 ** 9 <= LIM["refault_per_s"] * r["elapsed_ns"] else "WARN"))'),
    (PY, '"refault_per_s": 1,', '"refault_per_s": 2,'),
    # dirty pages
    (PY, 'x["dirty"] * worst[1] > worst[0] * x["cgfile"]):', 'x["dirty"] * worst[1] < worst[0] * x["cgfile"]):'),
    (PY, 'if x["cgfile"] > 0 and (worst is None', 'if x["cgfile"] >= 0 and (worst is None'),
    (PY, '"OK" if worst[0] * 100 <= LIM["dirty_pct"] * worst[1] else "WARN"))', '"OK" if worst[0] * 100 < LIM["dirty_pct"] * worst[1] else "WARN"))'),
    (PY, '"dirty_pct": 10,', '"dirty_pct": 11,'),
    # fitting the sums to the cgroup figure
    (PY, 'if x["held"] * 100 > x["cg"] * (100 + tol) or', 'if x["held"] * 100 >= x["cg"] * (100 + tol) or'),
    (PY, 'if x["held"] * 100 > x["cg"] * (100 + tol) or', 'if x["listed"] * 100 > x["cg"] * (100 + tol) or'),
    (PY, 'or x["listed"] * 100 < x["cg"] * (100 - tol)]', 'or x["listed"] * 100 <= x["cg"] * (100 - tol)]'),
    (PY, 'or x["listed"] * 100 < x["cg"] * (100 - tol)]', 'or x["held"] * 100 < x["cg"] * (100 - tol)]'),
    (PY, 'x["cg"] * (100 + tol) or x["listed"]', 'x["cg"] * (100 + tol) and x["listed"]'),
    (PY, '"cover_tol_pct": 10,', '"cover_tol_pct": 9,'),
    (PY, '"cover_tol_pct": 10,', '"cover_tol_pct": 11,'),
    (PY, 'lo = min(r["sums"], key=lambda x: x["listed"]', 'lo = max(r["sums"], key=lambda x: x["listed"]'),
    (PY, 'hi = max(r["sums"], key=lambda x: x["held"]', 'hi = min(r["sums"], key=lambda x: x["held"]'),
    (PY, 'if any(x["cg"] <= 0 for x in r["sums"]):', 'if False:'),
    (PY, '"limit=%d" % tol, "WARN" if out else "OK"))', '"limit=%d" % tol, "WARN" if len(out) > 1 else "OK"))'),
    (PY, '                len(out), pct(hi["held"]', '                min(len(out), 1), pct(hi["held"]'),
    # fincore
    (PY, 'if d["fincore"] != "present":', 'if False:'),
    (PY, 'for s in (first, last):', 'for s in (first,):'),
    (PY, 'for s in (first, last):', 'for s in (last,):'),
    (PY, 'if abs(s["fc"][k] - f["cache"]) > max(LIM["fincore_pages"],', 'if abs(s["fc"][k] - f["cache"]) >= max(LIM["fincore_pages"],'),
    (PY, 'if abs(s["fc"][k] - f["cache"]) > max(LIM["fincore_pages"],', 'if s["fc"][k] - f["cache"] > max(LIM["fincore_pages"],'),
    (PY, 'f["cache"] * LIM["fincore_pct"] // 100):', 'f["cache"] * 0 // 100):'),
    (PY, '"fincore_pages": 8,', '"fincore_pages": 7,'),
    (PY, '"fincore_pages": 8,', '"fincore_pages": 9,'),
    (PY, '"fincore_pct": 1}', '"fincore_pct": 2}'),
    (PY, '"UNKNOWN" if none or not n else ("WARN" if off else "OK")))', '"UNKNOWN" if not n else ("WARN" if off else "OK")))'),
    (PY, '"UNKNOWN" if none or not n else ("WARN" if off else "OK")))', '"UNKNOWN" if none or not n else ("OK" if off else "WARN")))'),
    # verdict and output
    (PY, 'side = [c[0] for c in r["checks"] if c[3] == "UNKNOWN" and c[0] == "fincore_crosscheck"]', 'side = []'),
    (PY, 'unk = [c[0] for c in r["checks"] if c[3] == "UNKNOWN" and c[0] != "fincore_crosscheck"]', 'unk = [c[0] for c in r["checks"] if c[3] == "UNKNOWN"]'),
    (PY, 'return "UNKNOWN", ",".join(unk + side)', 'return "UNKNOWN", ",".join(unk)'),
    (PY, 'return ("WARN" if warn else "OK"), ",".join(side) or "none"', 'return ("OK" if warn else "WARN"), ",".join(side) or "none"'),
    (PY, 'warn = [c[0] for c in r["checks"] if c[3] == "WARN"]', 'warn = [c[0] for c in r["checks"] if c[3] == "WARN" and c[0] != "fincore_crosscheck"]'),
    (PY, 'pct(x["held"], x["cg"] or 0), pct(x["listed"], x["cg"] or 0),', 'pct(x["listed"], x["cg"] or 0), pct(x["held"], x["cg"] or 0),'),
    (PY, 'pct(x["cg"] or 0, x["host"] or 0) if x["cg"] is not None else "-",', 'pct(x["host"] or 0, x["cg"] or 0) if x["cg"] is not None else "-",'),
    (PY, 'pct(x["listed"], x["host"] or 0), n(x["dirty"])))', 'pct(x["held"], x["host"] or 0), n(x["dirty"])))'),
    (PY, 'return {"OK": 0, "WARN": 1, "UNKNOWN": 2}[verdict(r)[0]]', 'return {"OK": 0, "WARN": 0, "UNKNOWN": 2}[verdict(r)[0]]'),
    (PY, 'return {"OK": 0, "WARN": 1, "UNKNOWN": 2}[verdict(r)[0]]', 'return {"OK": 0, "WARN": 1, "UNKNOWN": 1}[verdict(r)[0]]'),
    (PY, 'sys.stderr.write("cannot read %s: %s\\n" % (argv[1], e.strerror))\n        return 3', 'sys.stderr.write("cannot read %s: %s\\n" % (argv[1], e.strerror))\n        return 2'),
    # the collector: kinds of file
    (SH, 'return "store_" + name[5:]', 'return "store_" + name[4:]'),
    (SH, 'if name.endswith(".db"):', 'if name.endswith("db"):'),
    (SH, 'if name == "debug.log":', 'if name.startswith("debug.log"):'),
    (SH, 'r"debug\\.log[-.][0-9A-Za-z.-]+"', 'r"debug\\.log.*"'),
    (SH, 'r"[A-Za-z0-9_+.-]+\\.so(\\.[0-9]+)*"', 'r"[A-Za-z0-9_+.-]+\\.so.*"'),
    (SH, 'if name in ("postfiatd", "rippled"):', 'if name in ("postfiatd",):'),
    # the collector: finding files
    (SH, 'if stat.S_ISREG(st.st_mode) and target.startswith("/"):', 'if target.startswith("/"):'),
    (SH, 'if stat.S_ISREG(st.st_mode) and target.startswith("/"):', 'if stat.S_ISREG(st.st_mode):'),
    (SH, '        if src == "fd":\n            found[key][3] += 1', '        if src == "fd":\n            found[key][3] += 0'),
    (SH, 'if src not in found[key][2]:', 'if True:'),
    (SH, 'key=lambda x: int(x) if x.isdigit() else -1)', 'key=str)'),
    (SH, 'target = w[5][:-10] if w[5].endswith(" (deleted)") else w[5]', 'target = w[5]'),
    (SH, 'if stat.S_ISREG(st.st_mode) and str(st.st_ino) == w[4]:', 'if stat.S_ISREG(st.st_mode):'),
    (SH, 'for k in order if "fd" in found[k][2]}):', 'for k in order}):'),
    (SH, 'st = os.lstat(base + "/" + nm)', 'st = os.stat(base + "/" + nm)'),
    (SH, 'if took >= DIR_CAP:', 'if took > DIR_CAP:'),
    (SH, 'gone = target.endswith(" (deleted)")', 'gone = False'),
    (SH, 'r, nm = "other", label(OTHERS, key, "o")', 'r, nm = "other", nm'),
    (SH, 'label(DIRS, d, "d"), "+".join(src), nfd, 1 if gone else 0, size, via)', 'd, "+".join(src), nfd, 1 if gone else 0, size, via)'),
    (SH, '            emit("x ino=%d role=%s dir=%s name=%s reason=stat"', '            emit("x ino=%d role=%s dir=%s name=%s reason=stat "'),
    # the collector: overlay layers
    (SH, 'cs = cachestat(ask or openpath)', 'cs = cachestat(openpath)'),
    (SH, 'return p, ("upper" if has_upper and k == 0 else', 'return p, ("upper" if k == 0 else'),
    (SH, '"lower%d" % (k if has_upper else k + 1))', '"lower%d" % (k + 1))'),
    (SH, '            if layers is None:\n                break', '            if layers is None:\n                continue'),
    (SH, 'return None, "overlay"', 'return "", "overlay"'),
    (SH, 'return sorted(out, key=lambda x: -len(x[0]))', 'return out'),
    (SH, 'sum(1 for x in ov if x[1] is not None), sum(len(x[1] or []) for x in ov))))', 'len(ov), sum(len(x[1] or []) for x in ov))))'),
    (SH, 'layers = ([o["upperdir"]] if o.get("upperdir") else []) + \\\n                    [x for x in', 'layers = [x for x in'),
    # the collector: fincore, cgroup, meminfo, output
    (SH, 'sample(P, ov, i in (1, N))', 'sample(P, ov, i == 1)'),
    (SH, 'sample(P, ov, i in (1, N))', 'sample(P, ov, i == N)'),
    (SH, 'if with_fincore and FINCORE and ask is not None:', 'if with_fincore and FINCORE:'),
    (SH, 'if with_fincore and FINCORE and ask is not None:', 'if FINCORE and ask is not None and not with_fincore:'),
    (SH, 'emit("@tools fincore=%s" % ("present" if FINCORE else "missing"))', 'emit("@tools fincore=%s" % ("missing" if FINCORE else "present"))'),
    (SH, 'if line.startswith("0::"):', 'if line.startswith("1:"):'),
    (SH, 'm = kv(ROOT + "/proc/meminfo", MI_KEYS, ":")', 'm = kv(ROOT + "/proc/meminfo", MI_KEYS, " ")'),
    (SH, 'hashlib.sha256(("\\n".join(OUT) + "\\n").encode())', 'hashlib.sha256("\\n".join(OUT).encode())'),
    (SH, 'emit("@done %d t_ns=%d" % (i,', 'emit("@done %d t_ns=%d" % (i + 1,'),
    (SH, 'return tuple(int(x) for x in w) if len(w) == 5 else "nosys"', 'return tuple(int(x) for x in w[::-1]) if len(w) == 5 else "nosys"'),
]


def one(n):
    f, old, new = M[n]
    src = open(os.path.join(HERE, f)).read()
    if src.count(old) != 1:
        return n, "BADLIST", "text occurs %d times" % src.count(old)
    td = tempfile.mkdtemp(prefix="pagecache-mut.")
    try:
        for x in (PY, SH):
            shutil.copy(os.path.join(HERE, x), td)
        open(os.path.join(td, f), "w").write(src.replace(old, new))
        r = subprocess.run([sys.executable, os.path.join(HERE, "selftest.py")], capture_output=True, text=True,
                           env=dict(os.environ, TOOL_DIR=td), timeout=300)
        last = (r.stdout.strip().splitlines() or [""])[-1]
        if r.returncode == 0:
            return n, "SURVIVED", last
        if not last.startswith("checks="):
            return n, "CRASHED", (r.stderr.strip().splitlines() or [""])[-1][:80]
        return n, "killed", last
    finally:
        shutil.rmtree(td, ignore_errors=True)


def main():
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    base = subprocess.run([sys.executable, os.path.join(HERE, "selftest.py")], capture_output=True, text=True)
    print("unchanged: exit=%d %s" % (base.returncode, base.stdout.strip().splitlines()[-1]), flush=True)
    if base.returncode != 0:
        return 2
    tally = {"killed": 0, "SURVIVED": 0, "CRASHED": 0, "BADLIST": 0}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for n, what, note in ex.map(one, range(len(M))):
            tally[what] += 1
            f, old, new = M[n]
            print("%-8s %3d %s: %s  ->  %s  [%s]" % (what, n + 1, f, " ".join(old.split())[:60], " ".join(new.split())[:60], note), flush=True)
    print("mutants=%d killed=%d survived=%d crashed=%d badlist=%d" % (
        len(M), tally["killed"], tally["SURVIVED"], tally["CRASHED"], tally["BADLIST"]))
    return 0 if tally["killed"] == len(M) else 1


if __name__ == "__main__":
    sys.exit(main())
