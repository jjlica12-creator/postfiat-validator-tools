#!/usr/bin/env python3
"""mutants.py - mutation run: does selftest.py notice when smapsattr.py is wrong?

  python3 mutants.py            (run inside this folder; a few minutes)

Each mutant is the tool with one small change (text OLD replaced by NEW, first
place only).  The self-test must fail on every one.  Mutated copies live in a
temporary folder, which is removed.  Exit 0 = every mutant was caught.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
M = [
    # numbers
    ('v = (n * 2000 + d) // (2 * d)', 'v = (n * 1000) // d'),
    ('v = (n * 2000 + d) // (2 * d)', 'v = (n * 2000 + d - 1) // (2 * d)'),
    ('if d == 0:\n        return "n/a"', 'if d == 0:\n        return "0.0"'),
    ('return "%d.%d" % (v // 10, v % 10)', 'return "%d.%d" % (v // 10, v % 9)'),
    ('return "%+d" % n if n else "0"', 'return "%+d" % n'),
    ('return "%+d" % n if n else "0"', 'return "%d" % n if n else "0"'),
    # parsing
    ('if end <= start:', 'if end < start:'),
    ('if end <= start:', 'if False:'),
    ('if maps and start < maps[-1]["end"]:', 'if maps and start <= maps[-1]["end"]:'),
    ('if maps and start < maps[-1]["end"]:', 'if False:'),
    ('"name": (m.group(7) or "").strip()', '"name": (m.group(7) or "x").strip()'),
    ('if cur is None:\n            raise InputError', 'if cur is None:\n            continue\n            raise InputError'),
    ('if f.group(1) in cur:\n                raise InputError', 'if False:\n                raise InputError'),
    ('cur[f.group(1)] = int(f.group(2))', 'cur[f.group(1)] = int(f.group(2)) + (1 if f.group(1) == "Pss" else 0)'),
    ('elif re.fullmatch(r"\\w+:\\s+\\d+", line):\n            pass', 'elif True:\n            pass'),
    ('if not maps:\n        raise InputError', 'if False:\n        raise InputError'),
    ('if k not in v:\n                raise InputError', 'if False:\n                raise InputError'),
    ('if v["Size"] * KB != v["end"] - v["start"]:', 'if False:'),
    ('HEAD_RE = re.compile(r"([0-9a-f]+)-([0-9a-f]+) ([r-][w-][x-][ps])', 'HEAD_RE = re.compile(r"([0-9a-f]+)-([0-9a-f]+) ([r-][w-][x-][p])'),
    ('FIELD_RE = re.compile(r"(\\w+):\\s+(\\d+) kB")', 'FIELD_RE = re.compile(r"(\\w+):\\s*(\\d+)( kB)?")'),
    ('FIELDS = ("Size", "Rss", "Pss", "Private_Dirty", "Swap", "AnonHugePages")', 'FIELDS = ("Size", "Rss", "Pss", "Private_Dirty", "Swap")'),
    # snapshot format
    ('raise InputError("%s: %s" % (path, e.strerror))', 'raise'),
    ('raise InputError("%s: not UTF-8 text" % path)', 'raise'),
    ('if cut < 0:\n            raise InputError', 'if cut < 0:\n            cut = 0\n        if False:\n            raise InputError'),
    ('first = head.count("\\n") + 2', 'first = head.count("\\n") + 1'),
    ('first = 1', 'first = 0'),
    ('snap["meta"][k] = v.strip()', 'snap["meta"][k] = v'),
    ('elif sec in ("status_before", "status_after"):', 'elif sec in ("status_before",):'),
    ('elif sec in ("status_before", "status_after"):', 'elif sec in ("status_after",):'),
    ('elif sec in ("rollup_before", "rollup_after"):', 'elif sec in ("rollup_before",):'),
    ('elif sec in ("rollup_before", "rollup_after"):', 'elif sec in ("rollup_after",):'),
    ('snap[sec][k] = int(num.group(1))', 'snap["status_before"][k] = int(num.group(1))'),
    ('snap[sec][f.group(1)] = int(f.group(2))', 'snap["rollup_after"][f.group(1)] = int(f.group(2))'),
    ('snap["meta"]["utc_end"] = line.strip()', 'pass'),
    ('if snap["host_sha"] is not None and snap["host_sha"] != snap["sha"]:', 'if False:'),
    ('if snap["host_lines"] is not None and snap["host_lines"] != snap["lines"]:', 'if False:'),
    ('snap["lines"] = len(lines)', 'snap["lines"] = len(lines) + 1'),
    ('return 3 if str(e).startswith("MISMATCH") else 2', 'return 2'),
    ('return 3 if str(e).startswith("MISMATCH") else 2', 'return 3'),
    # classes
    ('return v["name"] == "" and v["perms"] == perms', 'return v["perms"] == perms'),
    ('return v["name"] == "" and v["perms"] == perms', 'return v["name"] == "" and v["perms"][3] == perms[3]'),
    ('if not (anon_private(t, "---p") and t["end"] % H == 0 and t["end"] - t["start"] < H and i > 0):',
     'if not (anon_private(t, "---p") and t["end"] - t["start"] < H and i > 0):'),
    ('if not (anon_private(t, "---p") and t["end"] % H == 0 and t["end"] - t["start"] < H and i > 0):',
     'if not (anon_private(t, "rw-p") and t["end"] % H == 0 and t["end"] - t["start"] < H and i > 0):'),
    ('t["end"] % H == 0 and t["end"] - t["start"] < H and i > 0):', 't["end"] % H == 0 and i > 0):'),
    ('while j >= 0 and anon_private(maps[j], "rw-p") and maps[j]["end"] == nxt["start"]:', 'while j >= 0 and anon_private(maps[j], "rw-p"):'),
    ('while j >= 0 and anon_private(maps[j], "rw-p") and maps[j]["end"] == nxt["start"]:', 'while j >= 0 and maps[j]["name"] == "" and maps[j]["end"] == nxt["start"]:'),
    ('nxt = maps[j]\n            if maps[j]["start"] <= base:', 'if maps[j]["start"] <= base:'),
    ('if maps[j]["start"] <= base:\n                break', 'if maps[j]["start"] < base:\n                break'),
    ('if maps[j]["start"] <= base:\n                break', 'if True:\n                break'),
    ('if not chain or chain[-1]["start"] > base:', 'if not chain:'),
    ('if not chain or chain[-1]["start"] > base:', 'if not chain or chain[-1]["start"] >= base:'),
    ('t["cls"] = "arena_reserve"', 't["cls"] = "anon_noaccess"'),
    ('mixed = chain[-1]["start"] < base', 'mixed = chain[-1]["start"] <= base'),
    ('mixed = chain[-1]["start"] < base', 'mixed = False'),
    ('if mixed:\n            chain[-1]["cls"] = "arena_heap_mixed"', 'if mixed:\n            chain[0]["cls"] = "arena_heap_mixed"'),
    ('"below_kb": (base - chain[-1]["start"]) // KB if mixed else 0', '"below_kb": (base - chain[-1]["start"]) // KB + 1 if mixed else 0'),
    ('"used_kb": (t["start"] - base) // KB, "reserve_kb": t["Size"]})', '"used_kb": (t["start"] - chain[-1]["start"]) // KB, "reserve_kb": t["Size"]})'),
    ('"used_kb": (t["start"] - base) // KB, "reserve_kb": t["Size"]})', '"used_kb": (t["start"] - base) // KB, "reserve_kb": 0})'),
    ('if anon_private(v, "rw-p") and v["start"] % H == 0 and v["end"] - v["start"] == H:',
     'if v["cls"] is None and anon_private(v, "rw-p") and v["end"] - v["start"] == H:'),
    ('if anon_private(v, "rw-p") and v["start"] % H == 0 and v["end"] - v["start"] == H:',
     'if v["cls"] is None and anon_private(v, "rw-p") and v["start"] % H == 0 and v["end"] - v["start"] >= H:'),
    ('if anon_private(v, "rw-p") and v["start"] % H == 0 and v["end"] - v["start"] == H:',
     'if v["cls"] is None and v["name"] == "" and v["start"] % H == 0 and v["end"] - v["start"] == H:'),
    ('"used_kb": heap_kb, "reserve_kb": 0})', '"used_kb": 0, "reserve_kb": 0})'),
    ('prev = maps[i - 1] if i > 0 and maps[i - 1]["end"] == v["start"] else None', 'prev = maps[i - 1] if i > 0 else None'),
    ('if name == "[heap]":\n            v["cls"] = "main_heap"', 'if name == "[heap]":\n            v["cls"] = "kernel"'),
    ('elif name == "[stack]":\n            v["cls"] = "main_stack"', 'elif name == "[stack]":\n            v["cls"] = "kernel"'),
    ('elif name.startswith("[anon"):', 'elif name.startswith("[anon:x"):'),
    ('if base_name.endswith(" (deleted)"):\n                base_name = base_name[:-10]', 'if False:\n                pass'),
    ('if v["perms"][3] == "s":\n                v["cls"] = "file_shared"', 'if False:\n                pass'),
    ('elif base_name == binary:', 'elif base_name.startswith(binary):'),
    ('elif base_name == binary:', 'elif binary in name:'),
    ('LIB_RE = re.compile(r"\\.so(\\.[0-9]+)*$")', 'LIB_RE = re.compile(r"\\.so")'),
    ('LIB_RE = re.compile(r"\\.so(\\.[0-9]+)*$")', 'LIB_RE = re.compile(r"\\.so$")'),
    ('elif v["perms"][3] != "p":\n            v["cls"] = "file_shared"', 'elif v["perms"][3] != "p":\n            v["cls"] = "anon_other"'),
    ('and prev["cls"] in (None, "anon_noaccess") and prev["Size"] <= guard_max_kb:', 'and prev["Size"] <= guard_max_kb:'),
    ('and prev["cls"] in (None, "anon_noaccess") and prev["Size"] <= guard_max_kb:', 'and prev["cls"] in (None, "anon_noaccess") and prev["Size"] < guard_max_kb:'),
    ('and prev["cls"] in (None, "anon_noaccess") and prev["Size"] <= guard_max_kb:', 'and prev["cls"] in (None, "anon_noaccess"):'),
    ('elif v["perms"] == "rw-p" and prev is not None and anon_private(prev, "---p") \\', 'elif prev is not None and anon_private(prev, "---p") \\'),
    ('prev["cls"] = "stack_guard"', 'pass'),
    ('elif v["perms"] == "rw-p" and prev is not None and prev["name"].startswith("/") \\\n                and prev["perms"][3] == "p":',
     'elif v["perms"] == "rw-p" and prev is not None and prev["name"].startswith("/"):'),
    ('elif v["perms"] == "rw-p" and prev is not None and prev["name"].startswith("/") \\', 'elif prev is not None and prev["name"].startswith("/") \\'),
    ('elif v["perms"] == "rw-p" and prev is not None and prev["name"].startswith("/") \\', 'elif v["perms"] == "rw-p" and prev is not None and prev["name"] \\'),
    ('elif v["perms"] == "---p":\n            v["cls"] = "anon_noaccess"', 'elif v["perms"] == "---p":\n            v["cls"] = "anon_other"'),
    ('heaps.sort(key=lambda h: h["base"])', 'pass'),
    ('for k in ("Rss", "Swap", "Private_Dirty", "AnonHugePages"):\n            h[k] = sum(v[k] for v in h["members"])',
     'for k in ("Rss", "Swap", "Private_Dirty", "AnonHugePages"):\n            h[k] = h["members"][0][k]'),
    ('h["footprint"] = h["Rss"] + h["Swap"]', 'h["footprint"] = h["Rss"]'),
    ('h["untouched_kb"] = None if h["mixed"] else h["used_kb"] - h["footprint"]', 'h["untouched_kb"] = h["used_kb"] - h["footprint"]'),
    ('h["untouched_kb"] = None if h["mixed"] else h["used_kb"] - h["footprint"]', 'h["untouched_kb"] = None if h["mixed"] else h["used_kb"] - h["Rss"]'),
    # totals
    ('t["count"] += 1', 't["count"] = 1'),
    ('for k in FIELDS:\n            t[k] += v[k]', 'for k in FIELDS:\n            t[k] = v[k]'),
    ('snap["footprint"] = snap["sum"]["Rss"] + snap["sum"]["Swap"]', 'snap["footprint"] = snap["sum"]["Rss"]'),
    ('if v["name"] != "[vsyscall]")', 'if v["name"] != "[vdso]")'),
    ('classify(snap["maps"], args.binary, args.heap_mb * 1024, args.guard_max_kb)', 'classify(snap["maps"], args.binary, 64 * 1024, args.guard_max_kb)'),
    ('classify(snap["maps"], args.binary, args.heap_mb * 1024, args.guard_max_kb)', 'classify(snap["maps"], args.binary, args.heap_mb * 1024, 64)'),
    ('classify(snap["maps"], args.binary, args.heap_mb * 1024, args.guard_max_kb)', 'classify(snap["maps"], "postfiatd", args.heap_mb * 1024, args.guard_max_kb)'),
    # text of one snapshot
    ('return "equal" if lo == hi else "inside the two reads"', 'return "inside the two reads"'),
    ('if lo <= value <= hi:', 'if lo < value < hi:'),
    ('if lo <= value <= hi:', 'if True:'),
    ('% (lo - value if value < lo else value - hi)', '% (value - hi)'),
    ('% (lo - value if value < lo else value - hi)', '% (lo - value)'),
    ('if t["count"] == 0:\n            continue\n        rows.append((c, t["count"], t["Size"], t["Rss"], t["Swap"], t["Rss"] + t["Swap"],',
     'rows.append((c, t["count"], t["Size"], t["Rss"], t["Swap"], t["Rss"] + t["Swap"],'),
    ('pct1(t["Rss"] + t["Swap"], fp), t["Private_Dirty"], t["AnonHugePages"]))', 'pct1(t["Rss"], fp), t["Private_Dirty"], t["AnonHugePages"]))'),
    ('pct1(t["Rss"] + t["Swap"], fp), t["Private_Dirty"], t["AnonHugePages"]))', 'pct1(t["Rss"] + t["Swap"], fp), t["AnonHugePages"], t["Private_Dirty"]))'),
    ('rows.append((c, t["count"], t["Size"], t["Rss"], t["Swap"], t["Rss"] + t["Swap"],', 'rows.append((c, t["count"], t["Size"], t["Swap"], t["Rss"], t["Rss"] + t["Swap"],'),
    ('rows.append(("all", s["count"], s["Size"], s["Rss"], s["Swap"], fp, pct1(fp, fp), s["Private_Dirty"], s["AnonHugePages"]))',
     'rows.append(("all", s["count"], s["Size"], s["Rss"], s["Swap"], fp, pct1(fp, fp), s["AnonHugePages"], s["Private_Dirty"]))'),
    ('if snap["rollup_before"]:', 'if True:'),
    ('("Rss: sum of mappings / smaps_rollup Rss", s["Rss"], rb.get("Rss"), ra.get("Rss")),', '("Rss: sum of mappings / smaps_rollup Rss", s["Rss"], ra.get("Rss"), rb.get("Rss")),'),
    ('("Pss: sum of mappings / smaps_rollup Pss", s["Pss"], rb.get("Pss"), ra.get("Pss")),', '("Pss: sum of mappings / smaps_rollup Pss", s["Pss"], ra.get("Pss"), rb.get("Pss")),'),
    ('("Pss: sum of mappings / smaps_rollup Pss", s["Pss"], rb.get("Pss"), ra.get("Pss")),', '("Pss: sum of mappings / smaps_rollup Pss", s["Rss"], rb.get("Pss"), ra.get("Pss")),'),
    ('("Swap: sum of mappings / smaps_rollup Swap", s["Swap"], rb.get("Swap"), ra.get("Swap")),', '("Swap: sum of mappings / smaps_rollup Swap", s["Swap"], rb.get("Rss"), ra.get("Swap")),'),
    ('("Rss: sum of mappings / status VmRSS", s["Rss"], sb.get("VmRSS"), sa.get("VmRSS")),', '("Rss: sum of mappings / status VmRSS", s["Rss"], sa.get("VmRSS"), sb.get("VmRSS")),'),
    ('("Swap: sum of mappings / status VmSwap", s["Swap"], sb.get("VmSwap"), sa.get("VmSwap")),', '("Swap: sum of mappings / status VmSwap", s["Swap"], sb.get("VmRSS"), sa.get("VmSwap")),'),
    ('("Size without [vsyscall] / status VmSize", snap["size_user"], sb.get("VmSize"), sa.get("VmSize"))):', '("Size without [vsyscall] / status VmSize", s["Size"], sb.get("VmSize"), sa.get("VmSize"))):'),
    ('if b is None or a is None:\n                continue', 'if b is None and a is None:\n                continue'),
    ('clean = [h for h in heaps if not h["mixed"]]', 'clean = heaps'),
    ('sum(1 for h in heaps if h["reserve_kb"] == 0), len(heaps) - len(clean)))', 'sum(1 for h in heaps if h["reserve_kb"] != 0), len(heaps) - len(clean)))'),
    ('used = sum(h["used_kb"] for h in heaps)', 'used = sum(h["used_kb"] for h in clean)'),
    ('% (used, len(heaps) * H, pct1(used, len(heaps) * H)))', '% (used, len(clean) * H, pct1(used, len(heaps) * H)))'),
    ('len(clean), sum(h["Rss"] for h in clean), sum(h["Swap"] for h in clean), sum(h["untouched_kb"] for h in clean)))',
     'len(clean), sum(h["Swap"] for h in clean), sum(h["Rss"] for h in clean), sum(h["untouched_kb"] for h in clean)))'),
    ('ah["Rss"] + ah["Swap"] + am["Rss"] + am["Swap"], pct1(', 'ah["Rss"] + ah["Swap"], pct1('),
    ('pct1(ah["Rss"] + ah["Swap"] + am["Rss"] + am["Swap"], fp)))', 'pct1(ah["Rss"] + ah["Swap"], fp)))'),
    ('cores = args.cores if args.cores else (', 'cores = (lambda: None)() or ('),
    ('limit = 8 * cores', 'limit = 8 * cores + 1'),
    ('most = min(len(heaps), limit - 1)', 'most = min(len(heaps), limit)'),
    ('most = min(len(heaps), limit - 1)', 'most = len(heaps)'),
    ('per = -(-len(heaps) // (limit - 1))', 'per = len(heaps) // (limit - 1)'),
    ('per = -(-len(heaps) // (limit - 1))', 'per = -(-len(heaps) // limit)'),
    ('if m.get("malloc_env_vars", "0") != "0":', 'if m.get("malloc_env_vars", "0") == "0":'),
    ('if heaps and cores:', 'if cores:'),
    ('th, snap["status_after"].get("Threads", "not given")))', 'th, snap["status_before"].get("Threads", "not given")))'),
    # comparison
    ('secs = int((datetime.datetime.strptime(tb, f) - datetime.datetime.strptime(ta, f)).total_seconds())',
     'secs = int((datetime.datetime.strptime(tb, f) - datetime.datetime.strptime(ta, f)).seconds) // 60 * 60'),
    ('x = a["totals"][c] if c != "all" else a["sum"]', 'x = a["totals"][c] if c != "all" else b["sum"]'),
    ('if x["count"] == 0 and y["count"] == 0:\n            continue', 'if x["count"] == 0 or y["count"] == 0:\n            continue'),
    ('rows.append((c, signed(y["count"] - x["count"]), signed(y["Size"] - x["Size"]), signed(y["Rss"] - x["Rss"]),',
     'rows.append((c, signed(y["count"] - x["count"]), signed(y["Size"] - x["Size"]), signed(x["Rss"] - y["Rss"]),'),
    ('signed(y["Swap"] - x["Swap"]), signed(y["Rss"] + y["Swap"] - x["Rss"] - x["Swap"])))', 'signed(y["Swap"] - x["Swap"]), signed(y["Rss"] - x["Rss"])))'),
    ('new = sorted(set(hb) - set(ha))', 'new = sorted(set(ha) - set(hb))'),
    ('d = (y["used_kb"] - x["used_kb"], y["Rss"] - x["Rss"], y["Swap"] - x["Swap"], y["footprint"] - x["footprint"])\n        if any(d):',
     'd = (y["used_kb"] - x["used_kb"], y["Rss"] - x["Rss"], y["Swap"] - x["Swap"], y["footprint"] - x["footprint"])\n        if d[3]:'),
    ('changes.append((base, "new", y["used_kb"], y["Rss"], y["Swap"], y["footprint"]))', 'changes.append((base, "new", 0, y["Rss"], y["Swap"], y["footprint"]))'),
    ('changes.append((base, "gone", -x["used_kb"], -x["Rss"], -x["Swap"], -x["footprint"]))', 'changes.append((base, "gone", x["used_kb"], x["Rss"], x["Swap"], x["footprint"]))'),
    ('up = sum(1 for c in changes if c[5] > 0)', 'up = sum(1 for c in changes if c[5] >= 0)'),
    ('down = sum(1 for c in changes if c[5] < 0)', 'down = sum(1 for c in changes if c[5] <= 0)'),
    ('len(both) + len(new) + len(gone) - up - down))', 'len(both) - up - down))'),
    ('sum(1 for c in changes if c[2] > 0), signed(sum(c[2] for c in changes if c[2] > 0)),', 'sum(1 for c in changes if c[5] > 0), signed(sum(c[2] for c in changes if c[2] > 0)),'),
    ('sum(1 for c in changes if c[2] < 0), signed(sum(c[2] for c in changes if c[2] < 0))))', 'sum(1 for c in changes if c[2] < 0), signed(sum(c[5] for c in changes if c[2] < 0))))'),
    ('changes.sort(key=lambda c: (-abs(c[5]), c[0]))', 'changes.sort(key=lambda c: (-c[5], c[0]))'),
    ('changes.sort(key=lambda c: (-abs(c[5]), c[0]))', 'changes.sort(key=lambda c: c[0])'),
    ('if changes:\n        L.append("Heaps with any change', 'if True:\n        L.append("Heaps with any change'),
    # files
    ('for n, s in enumerate(snaps, 1):\n                for c in CLASSES:', 'for n, s in enumerate(snaps[:1], 1):\n                for c in CLASSES:'),
    ('t["Private_Dirty"], t["Swap"], t["AnonHugePages"], t["Rss"] + t["Swap"]))', 't["Swap"], t["Private_Dirty"], t["AnonHugePages"], t["Rss"] + t["Swap"]))'),
    ('n, h["base"], len(h["members"]), 1 if h["mixed"] else 0, h["below_kb"], h["used_kb"], h["reserve_kb"],', 'n, h["base"], 1, 1 if h["mixed"] else 0, h["below_kb"], h["used_kb"], h["reserve_kb"],'),
    ('v["Size"], v["Rss"], v["Swap"], v["name"].replace(",", ";")))', 'v["Size"], v["Swap"], v["Rss"], v["name"].replace(",", ";")))'),
    ('if len(args.snapshots) > 2 or args.heap_mb < 1 or args.guard_max_kb < 0 or args.cores < 0:', 'if args.heap_mb < 1 or args.guard_max_kb < 0 or args.cores < 0:'),
    ('if len(args.snapshots) > 2 or args.heap_mb < 1 or args.guard_max_kb < 0 or args.cores < 0:', 'if len(args.snapshots) > 2 or args.guard_max_kb < 0 or args.cores < 0:'),
    ('return 2 if e.code else 0', 'return 0'),
    ('if len(snaps) == 2:\n        body += compare(snaps[0], snaps[1])', 'if len(snaps) == 2:\n        body += compare(snaps[1], snaps[0])'),
    ('if args.source:\n            parts += ["## Input", ""] + ["- " + s for s in args.source] + [""]', 'if True:\n            parts += ["## Input", ""] + ["- " + s for s in args.source] + [""]'),
    ('parts += ["## Input", ""] + ["- " + s for s in args.source] + [""]', 'parts += ["## Input", ""] + ["- " + s for s in args.source[:1]] + [""]'),
    ('for path in args.section:\n            with open(path) as fh:', 'for path in args.section[:1]:\n            with open(path) as fh:'),
    ('parts += [fh.read().rstrip("\\n"), ""]', 'parts += [fh.read(), ""]'),
    ('text = "\\n".join(body).rstrip("\\n") + "\\n"\n    sys.stdout.write(text)', 'text = "\\n".join(body).rstrip("\\n") + "\\n"'),
]


def main():
    with open(os.path.join(HERE, "smapsattr.py"), encoding="utf-8") as f:
        src = f.read()
    T = tempfile.mkdtemp(prefix="smapsattr-mutants.")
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
            env = dict(os.environ, SMAPSATTR=path, PYTHONDONTWRITEBYTECODE="1")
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
        if T and os.path.isdir(T) and os.path.basename(T).startswith("smapsattr-mutants."):
            shutil.rmtree(T)
    print("%d mutants, %d caught, %d survived, %d not applied" % (len(M), caught, survived, broken))
    return 0 if survived == 0 and broken == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
