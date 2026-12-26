#!/usr/bin/env python3
"""smapsattr.py - say where a process's memory sits, from a saved /proc/PID/smaps.

  python3 smapsattr.py SNAPSHOT                 one snapshot
  python3 smapsattr.py SNAPSHOT1 SNAPSHOT2      two snapshots of the same process, compared

A SNAPSHOT is the output of host-snapshot.sh (smaps with /proc/PID/status and
smaps_rollup read just before and after it) or a bare copy of /proc/PID/smaps.
Every mapping is put in exactly one class by the rules in NOTE.md ("How the tool
decides").  Standard library only; reads the given files and writes only the
files named with --csv, --heaps-csv, --maps-csv and --report.

Exit codes: 0 done, 2 unreadable input or usage, 3 a snapshot does not agree with
itself (smaps hash or line count differs from what the host printed).
"""
import argparse
import hashlib
import re
import sys

KB = 1024
FIELDS = ("Size", "Rss", "Pss", "Private_Dirty", "Swap", "AnonHugePages")
CLASSES = ("binary", "library", "file_shared", "file_other", "file_bss", "main_heap",
           "arena_heap", "arena_heap_mixed", "arena_reserve", "thread_stack", "stack_guard",
           "anon_named", "anon_other", "anon_noaccess", "main_stack", "kernel")
HEAD_RE = re.compile(r"([0-9a-f]+)-([0-9a-f]+) ([r-][w-][x-][ps]) ([0-9a-f]+) (\S+) (\d+)(?: +(.*))?")
FIELD_RE = re.compile(r"(\w+):\s+(\d+) kB")
LIB_RE = re.compile(r"\.so(\.[0-9]+)*$")
STATUS_KEYS = ("VmSize", "VmRSS", "VmSwap", "Threads")


class InputError(Exception):
    pass


def pct1(n, d):
    """n/d as a percentage with one decimal, halves up, integers only."""
    if d == 0:
        return "n/a"
    v = (n * 2000 + d) // (2 * d)
    return "%d.%d" % (v // 10, v % 10)


def signed(n):
    return "%+d" % n if n else "0"


def parse_smaps(lines, where):
    maps = []
    cur = None
    for no, line in lines:
        m = HEAD_RE.fullmatch(line)
        if m:
            start, end = int(m.group(1), 16), int(m.group(2), 16)
            if end <= start:
                raise InputError("%s line %d: empty or reversed range" % (where, no))
            if maps and start < maps[-1]["end"]:
                raise InputError("%s line %d: mapping overlaps or is out of order" % (where, no))
            cur = {"start": start, "end": end, "perms": m.group(3), "name": (m.group(7) or "").strip(),
                   "line": no, "flags": "", "cls": None}
            maps.append(cur)
            continue
        if cur is None:
            raise InputError("%s line %d: text before the first mapping" % (where, no))
        f = FIELD_RE.fullmatch(line)
        if f:
            if f.group(1) in cur:
                raise InputError("%s line %d: %s given twice" % (where, no, f.group(1)))
            cur[f.group(1)] = int(f.group(2))
        elif line.startswith("VmFlags:"):
            cur["flags"] = line[8:].strip()
        elif re.fullmatch(r"\w+:\s+\d+", line):
            pass                      # THPeligible, ProtectionKey: plain numbers, not used
        else:
            raise InputError("%s line %d: not a smaps line" % (where, no))
    if not maps:
        raise InputError("%s: no mappings found" % where)
    for v in maps:
        for k in FIELDS:
            if k not in v:
                raise InputError("%s line %d: mapping without %s" % (where, v["line"], k))
        if v["Size"] * KB != v["end"] - v["start"]:
            raise InputError("%s line %d: Size does not match the address range" % (where, v["line"]))
    return maps


def read_snapshot(path):
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError as e:
        raise InputError("%s: %s" % (path, e.strerror))
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise InputError("%s: not UTF-8 text" % path)
    snap = {"path": path, "meta": {}, "status_before": {}, "status_after": {},
            "rollup_before": {}, "rollup_after": {}, "host_sha": None, "host_lines": None}
    if not text.startswith("#@ "):
        body = text
        first = 1
    else:
        cut = text.find("\n#@ smaps\n")
        if cut < 0:
            raise InputError("%s: no '#@ smaps' section" % path)
        head = text[:cut + 1]
        body = text[cut + len("\n#@ smaps\n"):]
        first = head.count("\n") + 2
        sec = None
        for line in head.splitlines():
            if line.startswith("#@ "):
                sec = line[3:].strip()
                continue
            if sec == "meta":
                k, _, v = line.partition(" ")
                snap["meta"][k] = v.strip()
            elif sec in ("status_before", "status_after"):
                k, _, v = line.partition(":")
                num = re.fullmatch(r"\s*(\d+)( kB)?", v)
                if num:
                    snap[sec][k] = int(num.group(1))
            elif sec in ("rollup_before", "rollup_after"):
                f = FIELD_RE.fullmatch(line)
                if f:
                    snap[sec][f.group(1)] = int(f.group(2))
            elif sec == "smaps_sha256":
                snap["host_sha"] = line.strip()
            elif sec == "smaps_lines":
                snap["host_lines"] = int(line.strip())
            elif sec == "utc_end":
                snap["meta"]["utc_end"] = line.strip()
    snap["sha"] = hashlib.sha256(body.encode("utf-8")).hexdigest()
    lines = body.splitlines()
    snap["lines"] = len(lines)
    if snap["host_sha"] is not None and snap["host_sha"] != snap["sha"]:
        raise InputError("MISMATCH %s: smaps hash differs from the one the host printed" % path)
    if snap["host_lines"] is not None and snap["host_lines"] != snap["lines"]:
        raise InputError("MISMATCH %s: smaps line count differs from the one the host printed" % path)
    snap["maps"] = parse_smaps([(first + i, l) for i, l in enumerate(lines)], path)
    return snap


def anon_private(v, perms):
    return v["name"] == "" and v["perms"] == perms


def classify(maps, binary, heap_kb, guard_max_kb):
    """Give every mapping a class; return the list of arena heaps found."""
    H = heap_kb * KB
    heaps = []
    # 1. arena heaps that end in a reserved tail
    for i, t in enumerate(maps):
        if not (anon_private(t, "---p") and t["end"] % H == 0 and t["end"] - t["start"] < H and i > 0):
            continue
        base = t["end"] - H
        chain = []
        j = i - 1
        nxt = t
        while j >= 0 and anon_private(maps[j], "rw-p") and maps[j]["end"] == nxt["start"]:
            chain.append(maps[j])
            nxt = maps[j]
            if maps[j]["start"] <= base:
                break
            j -= 1
        if not chain or chain[-1]["start"] > base:
            continue                  # the writable part does not reach back to the heap's base
        t["cls"] = "arena_reserve"
        mixed = chain[-1]["start"] < base
        for v in chain:
            v["cls"] = "arena_heap"
        if mixed:
            chain[-1]["cls"] = "arena_heap_mixed"
        heaps.append({"base": base, "members": chain, "mixed": mixed,
                      "below_kb": (base - chain[-1]["start"]) // KB if mixed else 0,
                      "used_kb": (t["start"] - base) // KB, "reserve_kb": t["Size"]})
    # 2. arena heaps that are full (no tail left)
    for v in maps:
        if anon_private(v, "rw-p") and v["start"] % H == 0 and v["end"] - v["start"] == H:
            v["cls"] = "arena_heap"
            heaps.append({"base": v["start"], "members": [v], "mixed": False, "below_kb": 0,
                          "used_kb": heap_kb, "reserve_kb": 0})
    # 3. everything else
    for i, v in enumerate(maps):
        if v["cls"] is not None:
            continue
        prev = maps[i - 1] if i > 0 and maps[i - 1]["end"] == v["start"] else None
        name = v["name"]
        if name == "[heap]":
            v["cls"] = "main_heap"
        elif name == "[stack]":
            v["cls"] = "main_stack"
        elif name.startswith("[anon"):
            v["cls"] = "anon_named"
        elif name.startswith("["):
            v["cls"] = "kernel"
        elif name:
            base_name = name.rsplit("/", 1)[-1]
            if base_name.endswith(" (deleted)"):
                base_name = base_name[:-10]
            if v["perms"][3] == "s":
                v["cls"] = "file_shared"
            elif base_name == binary:
                v["cls"] = "binary"
            elif LIB_RE.search(base_name):
                v["cls"] = "library"
            else:
                v["cls"] = "file_other"
        elif v["perms"][3] != "p":
            v["cls"] = "file_shared"
        elif v["perms"] == "rw-p" and prev is not None and anon_private(prev, "---p") \
                and prev["cls"] in (None, "anon_noaccess") and prev["Size"] <= guard_max_kb:
            v["cls"] = "thread_stack"
            prev["cls"] = "stack_guard"
        elif v["perms"] == "rw-p" and prev is not None and prev["name"].startswith("/") \
                and prev["perms"][3] == "p":
            v["cls"] = "file_bss"
        elif v["perms"] == "---p":
            v["cls"] = "anon_noaccess"
        else:
            v["cls"] = "anon_other"
    heaps.sort(key=lambda h: h["base"])
    for h in heaps:
        for k in ("Rss", "Swap", "Private_Dirty", "AnonHugePages"):
            h[k] = sum(v[k] for v in h["members"])
        h["footprint"] = h["Rss"] + h["Swap"]
        h["untouched_kb"] = None if h["mixed"] else h["used_kb"] - h["footprint"]
    return heaps


def totals(maps):
    out = {c: dict.fromkeys(FIELDS, 0, ) for c in CLASSES}
    for c in CLASSES:
        out[c]["count"] = 0
    for v in maps:
        t = out[v["cls"]]
        t["count"] += 1
        for k in FIELDS:
            t[k] += v[k]
    return out


def analyse(snap, args):
    snap["heaps"] = classify(snap["maps"], args.binary, args.heap_mb * 1024, args.guard_max_kb)
    snap["totals"] = totals(snap["maps"])
    snap["sum"] = {k: sum(v[k] for v in snap["maps"]) for k in FIELDS}
    snap["sum"]["count"] = len(snap["maps"])
    snap["footprint"] = snap["sum"]["Rss"] + snap["sum"]["Swap"]
    snap["size_user"] = sum(v["Size"] for v in snap["maps"] if v["name"] != "[vsyscall]")
    return snap


def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "| " + " | ".join("---" if i == 0 else "---:" for i in range(len(head))) + " |"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return out


def bracket(value, before, after):
    lo, hi = min(before, after), max(before, after)
    if lo <= value <= hi:
        return "equal" if lo == hi else "inside the two reads"
    return "outside the two reads by %d kB" % (lo - value if value < lo else value - hi)


def describe(snap, label, args):
    L = []
    m = snap["meta"]
    L.append("### Snapshot %s" % label)
    L.append("")
    L.append("- smaps: %d lines, %d mappings, SHA-256 `%s`%s" % (
        snap["lines"], len(snap["maps"]), snap["sha"],
        " (equal to the hash printed on the host)" if snap["host_sha"] else " (bare smaps file, no host hash)"))
    if m:
        L.append("- read %s to %s UTC, kernel %s, %s CPUs, malloc settings in the process environment: %s" % (
            m.get("utc_start", "?"), m.get("utc_end", "?"), m.get("kernel", "?"), m.get("cores", "?"),
            m.get("malloc_env_vars", "?")))
    L.append("")
    fp = snap["footprint"]
    rows = []
    for c in CLASSES:
        t = snap["totals"][c]
        if t["count"] == 0:
            continue
        rows.append((c, t["count"], t["Size"], t["Rss"], t["Swap"], t["Rss"] + t["Swap"],
                     pct1(t["Rss"] + t["Swap"], fp), t["Private_Dirty"], t["AnonHugePages"]))
    s = snap["sum"]
    rows.append(("all", s["count"], s["Size"], s["Rss"], s["Swap"], fp, pct1(fp, fp), s["Private_Dirty"], s["AnonHugePages"]))
    L += table(("class", "mappings", "Size kB", "Rss kB", "Swap kB", "Rss+Swap kB", "share %", "Private_Dirty kB", "AnonHugePages kB"), rows)
    L.append("")
    if snap["rollup_before"]:
        L.append("Check against the kernel's own totals (read just before and just after smaps):")
        L.append("")
        rb, ra, sb, sa = snap["rollup_before"], snap["rollup_after"], snap["status_before"], snap["status_after"]
        rows = []
        for name, mine, b, a in (
                ("Rss: sum of mappings / smaps_rollup Rss", s["Rss"], rb.get("Rss"), ra.get("Rss")),
                ("Swap: sum of mappings / smaps_rollup Swap", s["Swap"], rb.get("Swap"), ra.get("Swap")),
                ("Pss: sum of mappings / smaps_rollup Pss", s["Pss"], rb.get("Pss"), ra.get("Pss")),
                ("Rss: sum of mappings / status VmRSS", s["Rss"], sb.get("VmRSS"), sa.get("VmRSS")),
                ("Swap: sum of mappings / status VmSwap", s["Swap"], sb.get("VmSwap"), sa.get("VmSwap")),
                ("Size without [vsyscall] / status VmSize", snap["size_user"], sb.get("VmSize"), sa.get("VmSize"))):
            if b is None or a is None:
                continue
            rows.append((name, mine, b, a, bracket(mine, b, a)))
        L += table(("figure", "from smaps", "before", "after", "result"), rows)
        L.append("")
    heaps = snap["heaps"]
    H = args.heap_mb * 1024
    clean = [h for h in heaps if not h["mixed"]]
    L.append("Arena heaps (%d MB windows): %d found, %d of them full, %d sharing a mapping with other memory." % (
        args.heap_mb, len(heaps), sum(1 for h in heaps if h["reserve_kb"] == 0), len(heaps) - len(clean)))
    if heaps:
        used = sum(h["used_kb"] for h in heaps)
        L.append("")
        L.append("- writable part of all heaps: %d kB of %d kB reserved (%s %%)" % (used, len(heaps) * H, pct1(used, len(heaps) * H)))
        L.append("- in the %d heaps with a mapping of their own: Rss %d kB, Swap %d kB, writable but neither resident nor swapped %d kB" % (
            len(clean), sum(h["Rss"] for h in clean), sum(h["Swap"] for h in clean), sum(h["untouched_kb"] for h in clean)))
        ah = snap["totals"]["arena_heap"]
        am = snap["totals"]["arena_heap_mixed"]
        L.append("- arena heap classes together: %d kB resident or swapped, %s %% of the process" % (
            ah["Rss"] + ah["Swap"] + am["Rss"] + am["Swap"], pct1(ah["Rss"] + ah["Swap"] + am["Rss"] + am["Swap"], fp)))
    cores = args.cores if args.cores else (int(m["cores"]) if m.get("cores", "").isdigit() else None)
    if heaps and cores:
        limit = 8 * cores
        most = min(len(heaps), limit - 1)
        per = -(-len(heaps) // (limit - 1))
        L.append("- glibc's default arena limit for %d CPUs is %d, the main arena included, so these %d heaps belong to "
                 "between 1 and %d arenas; at least one arena has %d or more heaps. smaps does not show which heap "
                 "belongs to which arena." % (cores, limit, len(heaps), most, per))
        if m.get("malloc_env_vars", "0") != "0":
            L.append("- the process environment has malloc settings, so the default limit may not apply.")
    th = snap["totals"]["thread_stack"]["count"]
    if th or snap["status_after"].get("Threads") is not None:
        L.append("- thread stack mappings: %d; threads in status: %s (the main thread uses `[stack]`; glibc keeps the "
                 "stacks of finished threads for reuse)" % (th, snap["status_after"].get("Threads", "not given")))
    L.append("")
    return L


def compare(a, b):
    L = ["### Change from snapshot 1 to snapshot 2", ""]
    ta, tb = a["meta"].get("utc_start"), b["meta"].get("utc_start")
    secs = None
    if ta and tb:
        import datetime
        f = "%Y-%m-%dT%H:%M:%SZ"
        try:
            secs = int((datetime.datetime.strptime(tb, f) - datetime.datetime.strptime(ta, f)).total_seconds())
        except ValueError:
            secs = None
    L.append("- time between the two reads: %s" % ("%d s" % secs if secs is not None else "not known (no read times in the input)"))
    L.append("")
    rows = []
    for c in CLASSES + ("all",):
        x = a["totals"][c] if c != "all" else a["sum"]
        y = b["totals"][c] if c != "all" else b["sum"]
        if x["count"] == 0 and y["count"] == 0:
            continue
        rows.append((c, signed(y["count"] - x["count"]), signed(y["Size"] - x["Size"]), signed(y["Rss"] - x["Rss"]),
                     signed(y["Swap"] - x["Swap"]), signed(y["Rss"] + y["Swap"] - x["Rss"] - x["Swap"])))
    L += table(("class", "mappings", "Size kB", "Rss kB", "Swap kB", "Rss+Swap kB"), rows)
    L.append("")
    ha = {h["base"]: h for h in a["heaps"]}
    hb = {h["base"]: h for h in b["heaps"]}
    new = sorted(set(hb) - set(ha))
    gone = sorted(set(ha) - set(hb))
    both = sorted(set(ha) & set(hb))
    L.append("Arena heaps: %d in both, %d new, %d gone." % (len(both), len(new), len(gone)))
    L.append("")
    changes = []
    for base in both:
        x, y = ha[base], hb[base]
        d = (y["used_kb"] - x["used_kb"], y["Rss"] - x["Rss"], y["Swap"] - x["Swap"], y["footprint"] - x["footprint"])
        if any(d):
            changes.append((base, "both") + d)
    for base in new:
        y = hb[base]
        changes.append((base, "new", y["used_kb"], y["Rss"], y["Swap"], y["footprint"]))
    for base in gone:
        x = ha[base]
        changes.append((base, "gone", -x["used_kb"], -x["Rss"], -x["Swap"], -x["footprint"]))
    up = sum(1 for c in changes if c[5] > 0)
    down = sum(1 for c in changes if c[5] < 0)
    L.append("- heaps whose Rss+Swap rose: %d (together %s kB); fell: %d (together %s kB); unchanged: %d" % (
        up, signed(sum(c[5] for c in changes if c[5] > 0)), down, signed(sum(c[5] for c in changes if c[5] < 0)),
        len(both) + len(new) + len(gone) - up - down))
    L.append("- heaps whose writable part grew: %d (together %s kB); shrank: %d (together %s kB)" % (
        sum(1 for c in changes if c[2] > 0), signed(sum(c[2] for c in changes if c[2] > 0)),
        sum(1 for c in changes if c[2] < 0), signed(sum(c[2] for c in changes if c[2] < 0))))
    L.append("")
    changes.sort(key=lambda c: (-abs(c[5]), c[0]))
    if changes:
        L.append("Heaps with any change, largest Rss+Swap change first:")
        L.append("")
        L += table(("heap base", "in", "writable kB", "Rss kB", "Swap kB", "Rss+Swap kB"),
                   [("`%x`" % c[0], c[1], signed(c[2]), signed(c[3]), signed(c[4]), signed(c[5])) for c in changes])
        L.append("")
    return L


def write_csvs(snaps, args):
    if args.csv:
        with open(args.csv, "w") as fh:
            fh.write("snapshot,class,mappings,size_kb,rss_kb,pss_kb,private_dirty_kb,swap_kb,anon_huge_kb,rss_plus_swap_kb\n")
            for n, s in enumerate(snaps, 1):
                for c in CLASSES:
                    t = s["totals"][c]
                    fh.write("%d,%s,%d,%d,%d,%d,%d,%d,%d,%d\n" % (n, c, t["count"], t["Size"], t["Rss"], t["Pss"],
                                                             t["Private_Dirty"], t["Swap"], t["AnonHugePages"], t["Rss"] + t["Swap"]))
    if args.heaps_csv:
        with open(args.heaps_csv, "w") as fh:
            fh.write("snapshot,base,mappings,mixed,below_base_kb,writable_kb,reserve_kb,rss_kb,swap_kb,private_dirty_kb,anon_huge_kb,rss_plus_swap_kb,untouched_kb\n")
            for n, s in enumerate(snaps, 1):
                for h in s["heaps"]:
                    fh.write("%d,%x,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%s\n" % (
                        n, h["base"], len(h["members"]), 1 if h["mixed"] else 0, h["below_kb"], h["used_kb"], h["reserve_kb"],
                        h["Rss"], h["Swap"], h["Private_Dirty"], h["AnonHugePages"], h["footprint"],
                        "" if h["untouched_kb"] is None else h["untouched_kb"]))
    if args.maps_csv:
        with open(args.maps_csv, "w") as fh:
            fh.write("snapshot,start,end,perms,class,size_kb,rss_kb,swap_kb,name\n")
            for n, s in enumerate(snaps, 1):
                for v in s["maps"]:
                    fh.write("%d,%x,%x,%s,%s,%d,%d,%d,%s\n" % (n, v["start"], v["end"], v["perms"], v["cls"],
                                                           v["Size"], v["Rss"], v["Swap"], v["name"].replace(",", ";")))


def main(argv=None):
    p = argparse.ArgumentParser(description="Attribute a process's memory from saved /proc/PID/smaps snapshots.")
    p.add_argument("snapshots", nargs="+", metavar="SNAPSHOT")
    p.add_argument("--binary", default="postfiatd", help="file name of the main program (default postfiatd)")
    p.add_argument("--cores", type=int, default=0, help="CPU count, when the snapshot does not give it")
    p.add_argument("--heap-mb", type=int, default=64, help="size of one glibc arena heap in MB (default 64, 64-bit glibc)")
    p.add_argument("--guard-max-kb", type=int, default=64, help="largest no-access mapping taken as a stack guard (default 64)")
    p.add_argument("--csv", help="write the class totals here")
    p.add_argument("--heaps-csv", help="write one row per arena heap here")
    p.add_argument("--maps-csv", help="write one row per mapping, with its class, here")
    p.add_argument("--report", help="write a Markdown report here")
    p.add_argument("--source", action="append", default=[], help="a line for the report's Input section")
    p.add_argument("--section", action="append", default=[], help="a Markdown file to append to the report")
    try:
        args = p.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    if len(args.snapshots) > 2 or args.heap_mb < 1 or args.guard_max_kb < 0 or args.cores < 0:
        sys.stderr.write("error: give one or two snapshots, and positive sizes\n")
        return 2
    snaps = []
    try:
        for path in args.snapshots:
            snaps.append(analyse(read_snapshot(path), args))
    except InputError as e:
        sys.stderr.write("error: %s\n" % e)
        return 3 if str(e).startswith("MISMATCH") else 2
    body = []
    for n, s in enumerate(snaps, 1):
        body += describe(s, n, args)
    if len(snaps) == 2:
        body += compare(snaps[0], snaps[1])
    text = "\n".join(body).rstrip("\n") + "\n"
    sys.stdout.write(text)
    write_csvs(snaps, args)
    if args.report:
        parts = ["# Where the node's memory sits: smaps attribution", ""]
        if args.source:
            parts += ["## Input", ""] + ["- " + s for s in args.source] + [""]
        parts += ["## What the tool found", "", text.rstrip("\n"), ""]
        for path in args.section:
            with open(path) as fh:
                parts += [fh.read().rstrip("\n"), ""]
        with open(args.report, "w") as fh:
            fh.write("\n".join(parts).rstrip("\n") + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
