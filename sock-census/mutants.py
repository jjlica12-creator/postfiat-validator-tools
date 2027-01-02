#!/usr/bin/env python3
"""Mutation run of sock-census: each entry changes one place in a copy of the
folder; the self-test of that copy must then fail with at least one FAIL line.
Use: python3 mutants.py     Exit 0 when every mutant is killed that way.
An unchanged copy must pass first. A mutant whose text is not found exactly once
(or, with an occurrence number, at least that often) is NOTAPPLIED; a self-test
that stops with an error instead of reporting FAIL lines is STOPPED. Both count
as failures of this script. One self-test runs at a time; the copies live in a
temporary folder that is removed.

Left out on purpose: changes whose only effect is an exception in the analyzer
(a guard removed in front of arithmetic on a missing value). The first run of
this list showed two of them as STOPPED: `any` for `all` in need(), and the
descriptor walk dropped from the inputs of the nodefds check."""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = ("sockcensus.py", "host-collect.py", "recount.awk", "compare.sh", "selftest.py")
A, C, R = "sockcensus.py", "host-collect.py", "recount.awk"
N3 = 'u = need("ss", "extra", "scan")'
# file, text, replacement, which occurrence (1-based; 0 = the only one)
M = [
    (A, 'ESTAB_STATES = ("ESTAB", "CLOSE-WAIT")', 'ESTAB_STATES = ("ESTAB",)', 0),
    (A, 'return int(v) if v is not None and v.isdigit() else None', 'return int(v) if v is not None and v.isdigit() else 0', 0),
    (A, 'p[1] in ("before", "after"):', 'p[1] in ("before",):', 0),
    (A, 'if cur is not None and a.get("i") == cur["i"]:', 'if cur is not None:', 0),
    (A, 'D["stray"] += 1', 'pass', 0),
    (A, 'if cur["k"] and cur["k"][-1].get("ino") == a.get("ino"):', 'if cur["k"]:', 0),
    (A, 'cur["x"].append("holder-line")', 'pass', 0),
    (A, 'cur["x"].append(a.get("what", "?"))', 'pass', 0),
    (A, 'cur["x"].append("line")', 'pass', 0),
    (A, 'return k.get("state") == "LISTEN" or (', 'return k.get("state") == "LISTEN" and (', 0),
    (A, 'k.get("proto") in ("udp", "raw"))', 'k.get("proto") in ("udp",))', 0),
    (A, 'k.get("proto") in ("udp", "raw"))', 'k.get("proto") in ("raw",))', 0),
    (A, 'if c == "0" or p == "0":', 'if c == "0" and p == "0":', 0),
    (A, 'if c == "0" or p == "0":', 'if c == "0":', 0),
    (A, 'if c == "0" or p == "0":', 'if p == "0":', 0),
    (A, 'if c == "1" and p == "1":', 'if c == "1" or p == "1":', 0),
    (A, 'have_ss = "ss" not in x and "line" not in x', 'have_ss = "ss" not in x', 0),
    (A, 'have_ss = "ss" not in x and "line" not in x', 'have_ss = "line" not in x', 0),
    (A, 'have_extra = not any(e in x for e in EXTRA_SOURCES)', 'have_extra = True', 0),
    (A, 'EXTRA_SOURCES = ("netlink", "unix", "packet")', 'EXTRA_SOURCES = ("unix", "packet")', 0),
    (A, 'EXTRA_SOURCES = ("netlink", "unix", "packet")', 'EXTRA_SOURCES = ("netlink", "packet")', 0),
    (A, 'EXTRA_SOURCES = ("netlink", "unix", "packet")', 'EXTRA_SOURCES = ("netlink", "unix")', 0),
    (A, 'p is not None and "proc" not in x and', 'p is not None and', 0),
    (A, '"holder-line" not in x and num(p.get("denied")) == 0', 'num(p.get("denied")) == 0', 0),
    (A, '"holder-line" not in x and num(p.get("denied")) == 0', '"holder-line" not in x', 0),
    (A, 'num(p.get("denied")) == 0', 'num(p.get("denied")) in (0, None)', 0),
    (A, 'and all(num(k.get("holders")) == len(k["h"]) for k in s["k"]))', ')', 0),
    (A, 'live = [k for k in ks if k.get("state") != "TIME-WAIT"]', 'live = list(ks)', 0),
    (A, 'f["other"] = sum(1 for k in live if k.get("fam") not in ("4", "6"))', 'f["other"] = sum(1 for k in live if k.get("fam") not in ("4",))', 0),
    (A, 'f["tw"] = len(ks) - len(live)', 'f["tw"] = 0', 0),
    (A, 'f["noino"] = sum(1 for k in live if k.get("ino") == "0")', 'f["noino"] = 0', 0),
    (A, 'if k.get("ino") != "0" and k.get("sub") != "1" and not k["h"])', 'if k.get("sub") != "1" and not k["h"])', 0),
    (A, 'if k.get("ino") != "0" and k.get("sub") != "1" and not k["h"])', 'if k.get("ino") != "0" and not k["h"])', 0),
    (A, 'f["shared"] = sum(1 for k in live if len(k["h"]) >= 2)', 'f["shared"] = sum(1 for k in live if len(k["h"]) >= 1)', 0),
    (A, 'f["shared"] = sum(1 for k in live if len(k["h"]) >= 2)', 'f["shared"] = sum(1 for k in live if len(k["h"]) > 2)', 0),
    (A, 'out = [k for k in live if any(is_outside(h) == 1 for h in k["h"])]', 'out = [k for k in live if any(is_outside(h) == 0 for h in k["h"])]', 0),
    (A, 'f["flags_known"] = all(is_outside(h) is not None for k in live for h in k["h"])', 'f["flags_known"] = True', 0),
    (A, 'f["wild"] = sum(1 for k in live if is_listener(k) and k.get("l") == "wild")', 'f["wild"] = sum(1 for k in live if k.get("l") == "wild")', 0),
    (A, 'for h in k["h"] if h.get("who") == "node")', 'for h in k["h"] if h.get("who") != "none")', 0),
    (A, 'f["nodeheld"] = sum(num(h.get("fds")) or 0 for', 'f["nodeheld"] = sum(1 for', 0),
    (A, 'for _, n in PAIRS[:7])', 'for _, n in PAIRS[:6])', 0),
    (A, '("active", "passive", "fails", "resets", "curr"))', '("active", "passive", "fails", "resets"))', 0),
    (A, 'f["unlisted"] = f["used"] - f["listed"] if', 'f["unlisted"] = f["listed"] - f["used"] if', 0),
    (A, 'k.get("proto") == "tcp" and k.get("state") != "LISTEN"', 'k.get("proto") == "tcp"', 0),
    (A, '''               and k.get("ino") != "0")''', '''               )''', 0),
    (A, 'f["new"] = len(conn - prev) if prev is not None else 0', 'f["new"] = len(prev - conn) if prev is not None else 0', 0),
    (A, 'f["closed"] = len(prev - conn) if prev is not None else 0', 'f["closed"] = len(conn - prev) if prev is not None else 0', 0),
    (A, 'else (1, int(w[1:])) if', 'else (1, -int(w[1:])) if', 0),
    (A, 'complete = [s for s in D["samples"] if s["t1"] is not None]', 'complete = list(D["samples"])', 0),
    (A, '(complete[-1]["t0"] - complete[0]["t0"]) / 1e9', '(complete[-1]["t1"] - complete[0]["t0"]) / 1e9', 0),
    (A, 'xlines = sum(len(s["x"]) for s in D["samples"]) + D["stray"]', 'xlines = sum(len(s["x"]) for s in D["samples"])', 0),
    (A, 'cs = int(be["StartedAt"] == af["StartedAt"] and be["RestartCount"] == af["RestartCount"])', 'cs = int(be["StartedAt"] == af["StartedAt"])', 0),
    (A, 'cs = int(be["StartedAt"] == af["StartedAt"] and be["RestartCount"] == af["RestartCount"])', 'cs = int(be["RestartCount"] == af["RestartCount"])', 0),
    (A, 'key = (ino, k.get("proto") == "mptcp")', 'key = (ino, False)', 0),
    (A, 'r["seen"] += 1', 'r["seen"] = 1', 0),
    (A, 'r["last"] = idx\n', 'pass\n', 0),
    (A, 'r["maxh"] = max(r["maxh"], len(k["h"]))', 'r["maxh"] = len(k["h"])', 0),
    (A, '(k.get("l") == "dockerdns" or k.get("proto") == "netlink")\n', '(k.get("l") == "dockerdns")\n', 0),
    (A, '(k.get("l") == "dockerdns" or k.get("proto") == "netlink")\n', '(k.get("proto") == "netlink")\n', 0),
    (A, 'and all(h.get("comm") in outside_comm for h in outs)):', '):', 0),
    (A, 'if old is None or (num(h.get("fds")) or 0) > (num(old.get("fds")) or 0):', 'if old is None:', 0),
    (A, 'ok = (D["begin"] is not None and D["ns"] is not None and D["end"] and not D["error"]', 'ok = (D["begin"] is not None and D["end"] and not D["error"]', 0),
    (A, 'ok = (D["begin"] is not None and D["ns"] is not None and D["end"] and not D["error"]', 'ok = (D["begin"] is not None and D["ns"] is not None and not D["error"]', 0),
    (A, 'ok = (D["begin"] is not None and D["ns"] is not None and D["end"] and not D["error"]', 'ok = (D["begin"] is not None and D["ns"] is not None and D["end"]', 0),
    (A, 'and declared is not None and n == declared and len(D["samples"]) == declared and xlines == 0)', 'and declared is not None and len(D["samples"]) == declared and xlines == 0)', 0),
    (A, 'and declared is not None and n == declared and len(D["samples"]) == declared and xlines == 0)', 'and declared is not None and n == declared and xlines == 0)', 0),
    (A, 'and declared is not None and n == declared and len(D["samples"]) == declared and xlines == 0)', 'and declared is not None and n == declared and len(D["samples"]) == declared)', 0),
    (A, '"UNKNOWN" if cs is None else "OK" if cs == 1 else "WARN"', '"UNKNOWN" if cs is None else "WARN" if cs == 1 else "OK"', 0),
    (A, N3, 'u = need("ss", "scan")', 1), (A, N3, 'u = need("ss", "scan")', 2),
    (A, N3, 'u = need("ss", "scan")', 3), (A, N3, 'u = need("ss", "scan")', 4),
    (A, N3, 'u = need("ss", "extra")', 1), (A, N3, 'u = need("ss", "extra")', 2),
    (A, N3, 'u = need("ss", "extra")', 3),
    (A, N3, 'u = need("extra", "scan")', 1), (A, N3, 'u = need("extra", "scan")', 2),
    (A, N3, 'u = need("extra", "scan")', 3), (A, N3, 'u = need("extra", "scan")', 4),
    (A, 'G["holders"] = ("WARN" if bad else "OK"', 'G["holders"] = ("OK" if bad else "WARN"', 0),
    (A, 'if u is None and not all(f["flags_known"] for f in F):', 'if False:', 0),
    (A, '(unexp if r["unexp"] else exp).add(key)', '(exp if r["unexp"] else unexp).add(key)', 0),
    (A, 'if 1 in r["flags"]:', 'if True:', 0),
    (A, 'sh = [key for key in order if rows[key]["maxh"] >= 2]', 'sh = [key for key in order if rows[key]["maxh"] >= 1]', 0),
    (A, 'if is_listener(k) and k.get("l") == "wild"),', 'if k.get("l") == "wild"),', 0),
    (A, 'bad = [t for t in wl if t[1] not in expect_wild]', 'bad = [t for t in wl if t[0] not in expect_wild]', 0),
    (A, 'key=lambda t: (t[0], num(t[1]) or 0))', 'key=lambda t: (t[0], t[1]))', 0),
    (A, 'u = need("ss", "stat", "snmp")', 'u = need("stat", "snmp")', 0),
    (A, 'u = need("ss", "stat", "snmp")', 'u = need("ss", "snmp")', 0),
    (A, 'u = need("ss", "stat", "snmp")', 'u = need("ss", "stat")', 0),
    (A, '% (len(PAIRS) * n, len(diffs),', '% (len(PAIRS), len(diffs),', 0),
    (A, 'gaps = [f["nodefds"] - f["nodeheld"] for f in F]', 'gaps = [f["nodeheld"] - f["nodefds"] for f in F]', 0),
    (A, 'u = need("ss", "extra", "stat")', 'u = need("ss", "stat")', 0),
    (A, 'u = need("ss", "extra", "stat")', 'u = need("extra", "stat")', 0),
    (A, 'G["unlisted"] = ("WARN" if any(un) else "OK"', 'G["unlisted"] = ("WARN" if max(un) > 0 else "OK"', 0),
    (A, 'u = need("ss", "snmp")\n', 'u = need("snmp")\n', 0),
    (A, 'if u is None and (n < 2 or n != len(D["samples"])):', 'if u is None and (n < 2):', 0),
    (A, 'if u is None and (n < 2 or n != len(D["samples"])):', 'if u is None and (n != len(D["samples"])):', 0),
    (A, 'if min(d.values()) < 0:', 'if False:', 0),
    (A, 'opened = d["active"] + d["passive"]', 'opened = d["active"]', 0),
    (A, 'opened = d["active"] + d["passive"]', 'opened = d["passive"]', 0),
    (A, 'opened - d["fails"] - seen_new)', 'opened - seen_new)', 0),
    (A, 'opened - d["fails"] - seen_new)', 'opened - d["fails"])', 0),
    (A, 'seen_new = sum(f["new"] for f in F)', 'seen_new = F[-1]["new"]', 0),
    (A, 'G["coverage"] = ("OK" if unseen == 0 else "WARN"', 'G["coverage"] = ("OK" if unseen <= 0 else "WARN"', 0),
    (A, 'verdict = "UNKNOWN" if "UNKNOWN" in grades else "WARN" if "WARN" in grades else "OK"', 'verdict = "WARN" if "WARN" in grades else "UNKNOWN" if "UNKNOWN" in grades else "OK"', 0),
    (A, 'return {"OK": 0, "WARN": 1, "UNKNOWN": 2}[verdict]', 'return {"OK": 0, "WARN": 2, "UNKNOWN": 1}[verdict]', 0),
    (A, 'if len(paths) != 1:', 'if len(paths) < 1:', 0),
    (A, 'expect_wild = tuple(x for x in args.pop(0).split(",") if x)', 'expect_wild = (args.pop(0),)', 0),
    (A, 'outside_comm = tuple(x for x in args.pop(0).split(",") if x)', 'args.pop(0)', 0),
    (C, 'OK_CHARS = "._:[]/-"', 'OK_CHARS = "._:[]/-;"', 0),
    (C, 'a, p = text.rsplit(":", 1)', 'a, p = text.split(":", 1)', 0),
    (C, 'if a.startswith("[") and a.endswith("]"):', 'if False:', 0),
    (C, 'if "%" in a:', 'if False:', 0),
    (C, 'if a.startswith("::ffff:"):', 'if False:', 0),
    (C, 'if a in ("*", "0.0.0.0", "::"):', 'if a in ("0.0.0.0", "::"):', 0),
    (C, 'if a in ("*", "0.0.0.0", "::"):', 'if a in ("*", "::"):', 0),
    (C, 'if a in ("*", "0.0.0.0", "::"):', 'if a in ("*", "0.0.0.0"):', 0),
    (C, 'if a == "127.0.0.11":', 'if False:', 0),
    (C, 'if a == "::1" or a.startswith("127."):', 'if a.startswith("127."):', 0),
    (C, 'if a == "::1" or a.startswith("127."):', 'if a == "::1":', 0),
    (C, 'zip(rows[0][1:], rows[1][1:])', 'zip(rows[0][1:], rows[1][2:])', 0),
    (C, 'if line.startswith("0::"):', 'if line.startswith("1::"):', 0),
    (C, 'if not node.isdigit() or int(node) <= 0:', 'if not node.isdigit():', 0),
    (C, 'str(int(net == hostnet))))', 'str(int(net != hostnet))))', 0),
    (C, 'local = set(s["la"] for s in socks if addr_class(s["la"]) is None)', 'local = set()', 0),
    (C, 'if s.get("kernel") and s["ino"] not in held:', 'if s.get("kernel"):', 0),
    (C, '"kernel": spec[1] == "nl" and p[2] == "0"})', '"kernel": False})', 0),
    (C, 'sub = int(s["proto"] == "tcp" and s["ino"] in msk)', 'sub = int(s["ino"] in msk)', 0),
    (C, 'if s["ino"] != "0" and not sub else {}', 'if s["ino"] != "0" else {}', 0),
    (C, 'lp = s["lp"] if bound or s["lp"] == "-" or s["lp"] in listen else "eph"', 'lp = s["lp"] if bound or s["lp"] == "-" else "eph"', 0),
    (C, 'or s["rp"] in listen or (s["rp"].isdigit() and int(s["rp"]) < 1024)', 'or (s["rp"].isdigit() and int(s["rp"]) < 1024)', 0),
    (C, 'and int(s["rp"]) < 1024)', 'and int(s["rp"]) < 100)', 0),
    (C, 'rc = peers.setdefault(s["ra"], "peer%d" % (len(peers) + 1))', 'rc = peers.setdefault(s["ra"], "peer%d" % len(peers))', 0),
    (C, 'rc = peers.setdefault(s["ra"], "peer%d" % (len(peers) + 1))', 'rc = "peer%d" % (len(peers) + 1)', 0),
    (C, 'nodefds += 1', 'nodefds = 1', 0),
    (C, 'held[t[8:-1]][pid] += 1', 'held[t[8:-1]][pid] = 1', 0),
    (C, 'gone += 1', 'pass', 0),
    (C, 'denied += 1', 'pass', 0),
    (C, 'scanned += 1', 'pass', 0),
    (C, 'h.link("/proc/%d/ns/net" % pid) == net)', 'h.link("/proc/%d/ns/net" % pid) != net)', 0),
    (C, 'h.sleep(max(0.0, i * interval - (h.mono() - t0)))', 'h.sleep(interval)', 0),
    (C, 'if i < samples:', 'if True:', 0),
    (C, '"-tuwMane"], "6"', '"-tuwane"], "6"', 0),
    (C, 'digest.update(b)', 'pass', 0),
    (C, 'w("x what=ss fam=%s" % fam)', 'pass', 0),
    (C, 'w("x what=%s" % spec[0])', 'pass', 0),
    (C, 'w("x what=proc")', 'pass', 0),
    (R, 'if (nh >= 2) c["shared"]++', 'if (nh >= 1) c["shared"]++', 0),
    (R, 'if (out) c["outside"]++', '', 0),
    (R, 'if (live && ino != "0" && isub != "1" && nh == 0)', 'if (live && ino != "0" && nh == 0)', 0),
    (R, 'live = (st != "TIME-WAIT")', 'live = 1', 0),
    (R, 'if (done > 1) {', 'if (done > 0) {', 0),
    (R, 'opened - (f1 - f0) - sn', 'opened - sn', 0),
    (R, 'if (w == "node") c["nodeheld"] += kv("fds")', 'if (w == "node") c["nodeheld"] += 1', 0),
]


def selftest(folder):
    try:
        r = subprocess.run([sys.executable, os.path.join(folder, "selftest.py")], capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return "stopped", "ran into its 120 s limit"
    lines = r.stdout.strip().splitlines()
    fails = [l for l in lines if l.startswith("FAIL ")]
    if not lines or not lines[-1].startswith("checks="):
        return "stopped", (r.stderr.strip().splitlines() or ["no output"])[-1][:120]
    if r.returncode == 0 and not fails:
        return "passed", lines[-1]
    return "failed", "%d FAIL lines; first: %s" % (len(fails), fails[0][5:125] if fails else "none")


def main():
    tmp = tempfile.mkdtemp(prefix="sockcensus-mut.")
    work = os.path.join(tmp, "copy")
    killed = survived = notapplied = stopped = 0
    try:
        def fresh():
            if os.path.isdir(work):
                shutil.rmtree(work)
            os.mkdir(work)
            for x in FILES:
                shutil.copy(os.path.join(HERE, x), work)
            shutil.copytree(os.path.join(HERE, "fixtures"), os.path.join(work, "fixtures"))
        fresh()
        state, how = selftest(work)
        print("UNCHANGED  the copy without a change: %s (%s)" % (state, how))
        if state != "passed":
            print("mutants=%d killed=0 survived=0 notapplied=0 stopped=0 unchanged_copy_failed=1" % len(M))
            return 1
        for n, (fn, old, new, which) in enumerate(M, 1):
            fresh()
            with open(os.path.join(HERE, fn)) as fh:
                src = fh.read()
            label = "%3d %s: %s -> %s" % (n, fn, " ".join(old.split())[:70], " ".join(new.split())[:60] or "(removed)")
            cnt = src.count(old)
            if (which == 0 and cnt != 1) or (which > 0 and cnt < which):
                notapplied += 1
                print("NOTAPPLIED " + label)
                continue
            if which == 0:
                src = src.replace(old, new)
            else:
                parts = src.split(old)
                src = old.join(parts[:which]) + new + old.join(parts[which:])
                label += " (occurrence %d of %d)" % (which, cnt)
            with open(os.path.join(work, fn), "w") as fh:
                fh.write(src)
            state, how = selftest(work)
            if state == "failed":
                killed += 1
                print("KILLED     %s  (%s)" % (label, how))
            elif state == "stopped":
                stopped += 1
                print("STOPPED    %s  (%s)" % (label, how))
            else:
                survived += 1
                print("SURVIVED   " + label)
            sys.stdout.flush()
    finally:
        if os.path.isdir(tmp) and os.path.basename(tmp).startswith("sockcensus-mut."):
            shutil.rmtree(tmp)
    print("mutants=%d killed=%d survived=%d notapplied=%d stopped=%d" % (len(M), killed, survived, notapplied, stopped))
    return 0 if killed == len(M) else 1


if __name__ == "__main__":
    sys.exit(main())
