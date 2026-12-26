#!/usr/bin/env python3
"""selftest.py - checks smapsattr.py on two hand-made snapshots.

  python3 selftest.py              (run inside this folder; a few seconds)
  python3 selftest.py --keep DIR   also leave the generated fixture files in DIR

The fixture is the table FIX below: one row per mapping with the class I expect,
typed by hand.  Expected class totals are summed here from that table, sharing no
code with the tool, and a few totals are also written out as plain numbers.
Exit 0 = every check passed.
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.environ.get("SMAPSATTR", os.path.join(HERE, "smapsattr.py"))
H = 0x4000000                      # 64 MB
A, B_, C, D, E, F = (0x7f0000000000 + i * H for i in range(6))
P7, P8, P9, P10, P11, P12 = (0x7f0000000000 + i * H for i in range(7, 13))
N14 = 0x7f0000000000 + 14 * H
G = 0x7f0040000000
Q = 0x7f0000000000 + 26 * H

# start, size kB, perms, name, Rss, Pss, Private_Dirty, Swap, AnonHugePages, expected class
FIX = [
    (0x10000000, 100, "r-xp", "/usr/local/bin/postfiatd", 60, 59, 0, 0, 0, "binary"),
    (0x10019000, 8, "rw-p", "/usr/local/bin/postfiatd", 8, 8, 7, 1, 0, "binary"),
    (0x1001b000, 12, "rw-p", "", 4, 4, 3, 8, 0, "file_bss"),
    (0x10020000, 4, "r--p", "/tmp/old/postfiatd (deleted)", 4, 2, 0, 0, 0, "binary"),
    (0x20000000, 200, "rw-p", "[heap]", 50, 50, 49, 30, 0, "main_heap"),
    # heap A: its own mapping, reserved tail
    (A, 1000, "rw-p", "", 700, 700, 690, 200, 0, "arena_heap"),
    (A + 1000 * 1024, 64536, "---p", "", 0, 0, 0, 0, 0, "arena_reserve"),
    # heap B: full, no tail
    (B_, 65536, "rw-p", "", 60000, 60000, 59000, 5000, 0, "arena_heap"),
    # heap C: directly behind the full heap B
    (C, 700, "rw-p", "", 310, 310, 300, 70, 0, "arena_heap"),
    (C + 700 * 1024, 64836, "---p", "", 0, 0, 0, 0, 0, "arena_reserve"),
    # heap at E: shares its mapping with 1024 kB of other memory below the base
    (E - 1024 * 1024, 3024, "rw-p", "", 300, 300, 280, 100, 0, "arena_heap_mixed"),
    (E + 2000 * 1024, 63536, "---p", "", 0, 0, 0, 0, 0, "arena_reserve"),
    # heap at F: writable part in two mappings
    (F, 400, "rw-p", "", 100, 100, 90, 0, 0, "arena_heap"),
    (F + 400 * 1024, 600, "rw-p", "", 50, 50, 45, 25, 0, "arena_heap"),
    (F + 1000 * 1024, 64536, "---p", "", 0, 0, 0, 0, 0, "arena_reserve"),
    # heap at P7: two mappings, the lower one starts 512 kB below the base
    (P7 - 512 * 1024, 812, "rw-p", "", 61, 61, 60, 7, 0, "arena_heap_mixed"),
    (P7 + 300 * 1024, 600, "rw-p", "", 33, 33, 32, 9, 0, "arena_heap"),
    (P7 + 900 * 1024, 64636, "---p", "", 0, 0, 0, 0, 0, "arena_reserve"),
    # heap at P8: nearly full, small tail; the mapping behind the tail is not a thread stack
    (P8, 65500, "rw-p", "", 1000, 1000, 990, 400, 0, "arena_heap"),
    (P8 + 65500 * 1024, 36, "---p", "", 0, 0, 0, 0, 0, "arena_reserve"),
    (P9, 200, "rw-p", "", 15, 15, 14, 2, 0, "anon_other"),
    # not a heap: a hole between the writable part and the no-access part
    (P10, 100, "rw-p", "", 3, 3, 2, 1, 0, "anon_other"),
    (P10 + 200 * 1024, 65336, "---p", "", 0, 0, 0, 0, 0, "anon_noaccess"),
    # not a heap: the part in front of the tail is executable
    (P11, 300, "rwxp", "", 6, 6, 5, 2, 0, "anon_other"),
    (P11 + 300 * 1024, 65236, "---p", "", 0, 0, 0, 0, 0, "anon_noaccess"),
    # not a heap: 64 MB, but one page off the boundary
    (P12 + 4096, 65536, "rw-p", "", 44, 44, 42, 46, 0, "anon_other"),
    # not a heap: no-access mapping ending on a boundary with nothing in front
    (G - 1024 * 1024, 1024, "---p", "", 0, 0, 0, 0, 0, "anon_noaccess"),
    # not a stack: the no-access mapping in front is larger than a guard
    (G, 32768, "rw-p", "", 11, 11, 10, 13, 2048, "anon_other"),
    # not a heap: writable part starts 100 kB above the base
    (G + 2 * H + 100 * 1024, 500, "rw-p", "", 17, 17, 16, 19, 0, "anon_other"),
    (G + 2 * H + 600 * 1024, 64936, "---p", "", 0, 0, 0, 0, 0, "anon_noaccess"),
    # not a heap: 64 MB on a boundary, but executable / one page too long / shared
    (G + 4 * H, 65536, "rwxp", "", 23, 23, 22, 0, 0, "anon_other"),
    (G + 6 * H, 65540, "rw-p", "", 29, 29, 28, 31, 0, "anon_other"),
    (G + 6 * H + 65540 * 1024, 1000, "---p", "", 0, 0, 0, 0, 0, "anon_noaccess"),
    (G + 8 * H, 65536, "rw-s", "", 37, 30, 0, 0, 0, "file_shared"),
    # shaped like a heap, but named
    (Q, 500, "rw-p", "[anon:tag]", 51, 51, 50, 52, 0, "anon_named"),
    (Q + 500 * 1024, 65036, "---p", "[anon:tag]", 0, 0, 0, 0, 0, "anon_named"),
    (Q + 2 * H, 65536, "rw-p", "/memfd:buf (deleted)", 53, 53, 52, 0, 0, "file_other"),
    # not a heap: the no-access part behind the writable one is longer than a whole heap
    (Q + 4 * H, 100, "rw-p", "", 7, 7, 6, 3, 0, "anon_other"),
    (Q + 4 * H + 100 * 1024, 130972, "---p", "", 0, 0, 0, 0, 0, "anon_noaccess"),
    # two thread stacks, then a guard of exactly the largest size, then one too large
    (0x7f1000000000, 4, "---p", "", 0, 0, 0, 0, 0, "stack_guard"),
    (0x7f1000001000, 8192, "rw-p", "", 20, 20, 18, 4, 0, "thread_stack"),
    (0x7f1000801000, 4, "---p", "", 0, 0, 0, 0, 0, "stack_guard"),
    (0x7f1000802000, 8192, "rw-p", "", 12, 12, 11, 0, 0, "thread_stack"),
    (0x7f1002000000, 64, "---p", "", 0, 0, 0, 0, 0, "stack_guard"),
    (0x7f1002010000, 100, "rw-p", "", 8, 8, 6, 0, 0, "thread_stack"),
    (0x7f1003000000, 68, "---p", "", 0, 0, 0, 0, 0, "anon_noaccess"),
    (0x7f1003011000, 100, "rw-p", "", 41, 41, 40, 43, 0, "anon_other"),
    # not a stack: a hole behind the guard-sized mapping / the mapping behind it is read-only
    (0x7f1004000000, 4, "---p", "", 0, 0, 0, 0, 0, "anon_noaccess"),
    (0x7f1004002000, 100, "rw-p", "", 54, 54, 53, 1, 0, "anon_other"),
    (0x7f1005000000, 4, "---p", "", 0, 0, 0, 0, 0, "anon_noaccess"),
    (0x7f1005001000, 100, "r--p", "", 2, 2, 0, 3, 0, "anon_other"),
    (0x7f2000000000, 64, "rw-p", "[anon:absl]", 4, 4, 4, 0, 0, "anon_named"),
    (0x7f2000010000, 512, "rw-p", "", 96, 96, 95, 416, 0, "anon_other"),
    (0x7f2000100000, 1500, "r-xp", "/usr/lib/x86_64-linux-gnu/libc.so.6", 600, 150, 0, 0, 0, "library"),
    (0x7f2000277000, 8, "rw-p", "/usr/lib/x86_64-linux-gnu/libc.so.6", 8, 8, 8, 0, 0, "library"),
    (0x7f2000279000, 52, "rw-p", "", 24, 24, 21, 5, 0, "file_bss"),
    (0x7f2000300000, 8, "r--p", "/usr/lib/libfoo.so.1.2 (deleted)", 3, 3, 0, 0, 0, "library"),
    (0x7f2000302000, 8, "r--p", "/opt/plug/mod.so", 5, 5, 0, 0, 0, "library"),
    (0x7f2000304000, 4, "r--p", "/opt/my.sofa", 1, 1, 0, 0, 0, "file_other"),
    (0x7f2000305000, 4, "r--p", "/usr/share/zoneinfo/UTC", 2, 2, 0, 0, 0, "file_other"),
    (0x7f2000306000, 4, "r--p", "", 1, 1, 0, 0, 0, "anon_other"),
    (0x7f2000310000, 4, "r--p", "/usr/local/bin/postfiatd-helper", 2, 2, 0, 0, 0, "file_other"),
    (0x7f2000311000, 4, "r--p", "/opt/postfiatd/data.bin", 3, 3, 0, 0, 0, "file_other"),
    (0x7f2000400000, 32, "rw-s", "/var/lib/postfiatd/db/ledger.db-shm", 32, 32, 32, 0, 0, "file_shared"),
    (0x7f2000408000, 16, "rw-p", "", 9, 9, 9, 5, 0, "anon_other"),
    (0x7f2000500000, 16, "r--p", "[vvar]", 0, 0, 0, 0, 0, "kernel"),
    (0x7f2000504000, 8, "r-xp", "[vdso]", 8, 0, 0, 0, 0, "kernel"),
    (0x7ffd00000000, 132, "rw-p", "[stack]", 9, 9, 5, 48, 0, "main_stack"),
    (0xffffffffff600000, 4, "--xp", "[vsyscall]", 0, 0, 0, 0, 0, "kernel"),
]


def second(fix):
    """Snapshot 2: the same process a little later."""
    out = []
    for r in fix:
        s = r[0]
        if s == A:                           # heap A grows by 500 kB
            out.append((A, 1500, "rw-p", "", 800, 800, 780, 250, 0, "arena_heap"))
        elif s == A + 1000 * 1024:
            out.append((A + 1500 * 1024, 64036, "---p", "", 0, 0, 0, 0, 0, "arena_reserve"))
        elif s == C:                         # heap C: 10 kB move from memory to swap, nothing else
            out.append((C, 700, "rw-p", "", 300, 300, 290, 80, 0, "arena_heap"))
        elif s == B_:                        # heap B is gone
            continue
        elif s == F + 400 * 1024:            # heap at F: 30 kB leave memory, 31 kB more in swap
            out.append((s, 600, "rw-p", "", 20, 20, 18, 56, 0, "arena_heap"))
        elif r[9] == "file_other":           # no mapping of this class is left
            continue
        elif s == G:                         # other anonymous memory shrinks in Rss
            out.append((G, 32768, "rw-p", "", 5, 5, 4, 13, 0, "anon_other"))
        else:
            out.append(r)
    # a new heap with a tail, and a third thread stack
    out.append((N14, 300, "rw-p", "", 77, 77, 70, 3, 0, "arena_heap"))
    out.append((N14 + 300 * 1024, 65236, "---p", "", 0, 0, 0, 0, 0, "arena_reserve"))
    out.append((0x7f1001003000, 4, "---p", "", 0, 0, 0, 0, 0, "stack_guard"))
    out.append((0x7f1001004000, 8192, "rw-p", "", 16, 16, 15, 0, 0, "thread_stack"))
    return sorted(out)


def smaps_text(fix):
    L = []
    for start, size, perms, name, rss, pss, pd, swap, ahp, _cls in fix:
        L.append("%x-%x %s 00000000 00:00 0%s" % (start, start + size * 1024, perms, " " * 26 + name if name else ""))
        L += ["Size: %18d kB" % size, "KernelPageSize:        4 kB", "Rss: %19d kB" % rss, "Pss: %19d kB" % pss,
              "Private_Dirty: %9d kB" % pd, "Swap: %18d kB" % swap, "AnonHugePages: %9d kB" % ahp,
              "THPeligible:           0", "VmFlags: rd wr mr mw me ac sd"]
    return "\n".join(L) + "\n"


def expected(fix):
    t = {}
    for start, size, perms, name, rss, pss, pd, swap, ahp, cls in fix:
        e = t.setdefault(cls, [0, 0, 0, 0, 0, 0, 0])
        for i, v in enumerate((1, size, rss, pss, pd, swap, ahp)):
            e[i] += v
    return t


def snapshot_text(fix, utc, rss_before, rss_after, swap_before, swap_after, cores=2, env=0, sha=None, lines=None):
    body = smaps_text(fix)
    rss = sum(r[4] for r in fix)
    swap = sum(r[7] for r in fix)
    pss = sum(r[5] for r in fix)
    size = sum(r[1] for r in fix if r[3] != "[vsyscall]")
    head = ["#@ meta", "utc_start %s" % utc, "kernel  6.8.0-test", "cores %d" % cores, "page_kb 4", "malloc_env_vars %d" % env,
            "#@ status_before", "Name:\tpostfiatd", "VmSize:\t%8d kB" % size, "VmRSS:\t%8d kB" % (rss + rss_before),
            "VmSwap:\t%8d kB" % (swap + swap_before), "Threads:\t4",
            "#@ rollup_before", "10000000-7ffd00021000 ---p 00000000 00:00 0    [rollup]",
            "Rss: %19d kB" % (rss - 2), "Pss: %19d kB" % pss, "Swap: %18d kB" % swap,
            "#@ rollup_after", "10000000-7ffd00021000 ---p 00000000 00:00 0    [rollup]",
            "Rss: %19d kB" % rss, "Pss: %19d kB" % (pss + 3), "Swap: %18d kB" % swap,
            "#@ status_after", "Name:\tpostfiatd", "VmSize:\t%8d kB" % (size + 8), "VmRSS:\t%8d kB" % (rss + rss_after),
            "VmSwap:\t%8d kB" % (swap + swap_after), "Threads:\t5",
            "#@ smaps_sha256", sha or hashlib.sha256(body.encode()).hexdigest(),
            "#@ smaps_lines", str(lines if lines is not None else body.count("\n")),
            "#@ utc_end", utc, "#@ smaps"]
    return "\n".join(head) + "\n" + body


checks = 0
failed = 0


def check(name, got, want):
    global checks, failed
    checks += 1
    if got != want:
        failed += 1
        print("FAIL %s\n   got:  %r\n   want: %r" % (name, got, want))


def run(*args):
    p = subprocess.run([sys.executable, TOOL] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return p.returncode, p.stdout, p.stderr


def row(text, section, first):
    """The table row starting with `first` after the heading `section`."""
    part = text.split(section, 1)[1]
    for line in part.splitlines():
        if line.startswith("| %s |" % first):
            return [c.strip() for c in line.strip("|").split("|")]
    return None


def csv_rows(path):
    with open(path) as fh:
        lines = fh.read().splitlines()
    return lines[0], [l.split(",") for l in lines[1:]]


def main():
    keep = sys.argv[2] if len(sys.argv) == 3 and sys.argv[1] == "--keep" else None
    T = tempfile.mkdtemp(prefix="smapsattr-selftest.")
    try:
        body(T)
        if keep:
            os.makedirs(keep, exist_ok=True)
            for n in ("a.txt", "b.txt", "bare.smaps"):
                shutil.copy(os.path.join(T, n), os.path.join(keep, n))
    finally:
        shutil.rmtree(T)
    print("%d checks, %d failed" % (checks, failed))
    return 1 if failed else 0


def body(T):
    def w(name, text):
        path = os.path.join(T, name)
        with open(path, "w") as fh:
            fh.write(text)
        return path

    fix2 = second(FIX)
    a = w("a.txt", snapshot_text(FIX, "2026-01-02T03:04:05Z", -4, 8, 12, 12))
    b = w("b.txt", snapshot_text(fix2, "2026-01-02T03:14:15Z", 0, 0, -5, -1, cores=3, env=1))
    bare = w("bare.smaps", smaps_text(FIX))
    ca, ha, ma = (os.path.join(T, n) for n in ("c.csv", "h.csv", "m.csv"))

    # --- one snapshot ---------------------------------------------------
    rc, out, err = run(a, "--csv", ca, "--heaps-csv", ha, "--maps-csv", ma)
    check("single exit", rc, 0)
    check("single stderr", err, "")
    head, rows = csv_rows(ma)
    check("maps.csv header", head, "snapshot,start,end,perms,class,size_kb,rss_kb,swap_kb,name")
    check("maps.csv row count", len(rows), len(FIX))
    for r, f in zip(rows, FIX):
        check("class of %x %s %s" % (f[0], f[2], f[3]), r[4], f[9])
        check("maps.csv row %x" % f[0], (r[0], r[1], r[2], r[3], r[5], r[6], r[7], r[8]),
              ("1", "%x" % f[0], "%x" % (f[0] + f[1] * 1024), f[2], str(f[1]), str(f[4]), str(f[7]), f[3]))
    exp = expected(FIX)
    head, rows = csv_rows(ca)
    check("classes.csv header", head, "snapshot,class,mappings,size_kb,rss_kb,pss_kb,private_dirty_kb,swap_kb,anon_huge_kb,rss_plus_swap_kb")
    check("classes.csv class order", [r[1] for r in rows],
          ["binary", "library", "file_shared", "file_other", "file_bss", "main_heap", "arena_heap", "arena_heap_mixed",
           "arena_reserve", "thread_stack", "stack_guard", "anon_named", "anon_other", "anon_noaccess", "main_stack", "kernel"])
    for r in rows:
        e = exp.get(r[1], [0] * 7)
        check("classes.csv %s" % r[1], [int(x) for x in r[2:]], e + [e[2] + e[5]])
    # the same, as plain numbers for four classes (count, Size, Rss, Pss, Private_Dirty, Swap, AnonHugePages)
    check("typed arena_heap", exp["arena_heap"], [7, 134336, 62193, 62193, 61147, 5704, 0])
    check("typed binary", exp["binary"], [3, 112, 72, 69, 7, 1, 0])
    check("typed anon_other", exp["anon_other"], [15, 231412, 358, 358, 342, 585, 2048])
    check("typed arena_heap_mixed", exp["arena_heap_mixed"], [2, 3836, 361, 361, 340, 107, 0])
    check("typed thread_stack", exp["thread_stack"], [3, 16484, 40, 40, 35, 4, 0])
    rss = sum(r[4] for r in FIX)
    swap = sum(r[7] for r in FIX)
    check("typed total Rss", rss, 63920)
    check("typed total Swap", swap, 6544)
    fp = rss + swap
    check("table row arena_heap", row(out, "### Snapshot 1", "arena_heap"),
          ["arena_heap", "7", "134336", "62193", "5704", "67897", "96.4", "61147", "0"])
    check("table row anon_other", row(out, "### Snapshot 1", "anon_other"),
          ["anon_other", "15", "231412", "358", "585", "943", "1.3", "342", "2048"])
    check("table row all", row(out, "### Snapshot 1", "all"),
          ["all", str(len(FIX)), str(sum(r[1] for r in FIX)), "63920", "6544", "70464", "100.0",
           str(sum(r[6] for r in FIX)), "2048"])
    check("no row for an empty class", row(out, "### Snapshot 1", "kernel") is not None and "| file_other | 0 |" not in out, True)
    sha = hashlib.sha256(smaps_text(FIX).encode()).hexdigest()
    n_lines = smaps_text(FIX).count("\n")
    check("header line", "- smaps: %d lines, %d mappings, SHA-256 `%s` (equal to the hash printed on the host)" % (n_lines, len(FIX), sha) in out, True)
    check("meta line", "- read 2026-01-02T03:04:05Z to 2026-01-02T03:04:05Z UTC, kernel 6.8.0-test, 2 CPUs, malloc settings in the process environment: 0" in out, True)
    # reconciliation
    sec = "Check against the kernel's own totals"
    pss = sum(r[5] for r in FIX)
    size = sum(r[1] for r in FIX) - 4
    check("recon rollup Rss", row(out, sec, "Rss: sum of mappings / smaps_rollup Rss"),
          ["Rss: sum of mappings / smaps_rollup Rss", "63920", "63918", "63920", "inside the two reads"])
    check("recon rollup Swap", row(out, sec, "Swap: sum of mappings / smaps_rollup Swap")[1:], ["6544", "6544", "6544", "equal"])
    check("recon rollup Pss", row(out, sec, "Pss: sum of mappings / smaps_rollup Pss")[1:],
          [str(pss), str(pss), str(pss + 3), "inside the two reads"])
    check("recon VmRSS", row(out, sec, "Rss: sum of mappings / status VmRSS")[1:], ["63920", "63916", "63928", "inside the two reads"])
    check("recon VmSwap", row(out, sec, "Swap: sum of mappings / status VmSwap")[1:], ["6544", "6556", "6556", "outside the two reads by 12 kB"])
    check("recon VmSize", row(out, sec, "Size without [vsyscall] / status VmSize")[1:], [str(size), str(size), str(size + 8), "inside the two reads"])
    # heaps
    check("heap summary", "Arena heaps (64 MB windows): 7 found, 1 of them full, 2 sharing a mapping with other memory." in out, True)
    check("heap writable", "- writable part of all heaps: 136636 kB of 458752 kB reserved (29.8 %)" in out, True)
    check("heap own", "- in the 5 heaps with a mapping of their own: Rss 62160 kB, Swap 5695 kB, writable but neither resident nor swapped 65881 kB" in out, True)
    check("heap classes together", "- arena heap classes together: 68365 kB resident or swapped, 97.0 % of the process" in out, True)
    check("arena limit", "- glibc's default arena limit for 2 CPUs is 16, the main arena included, so these 7 heaps belong to between 1 and 7 arenas; at least one arena has 1 or more heaps." in out, True)
    check("no env warning", "malloc settings, so the default limit" in out, False)
    check("threads line", "- thread stack mappings: 3; threads in status: 5 (" in out, True)
    head, rows = csv_rows(ha)
    check("heaps.csv header", head, "snapshot,base,mappings,mixed,below_base_kb,writable_kb,reserve_kb,rss_kb,swap_kb,private_dirty_kb,anon_huge_kb,rss_plus_swap_kb,untouched_kb")
    check("heaps.csv rows", rows, [
        ["1", "%x" % A, "1", "0", "0", "1000", "64536", "700", "200", "690", "0", "900", "100"],
        ["1", "%x" % B_, "1", "0", "0", "65536", "0", "60000", "5000", "59000", "0", "65000", "536"],
        ["1", "%x" % C, "1", "0", "0", "700", "64836", "310", "70", "300", "0", "380", "320"],
        ["1", "%x" % E, "1", "1", "1024", "2000", "63536", "300", "100", "280", "0", "400", ""],
        ["1", "%x" % F, "2", "0", "0", "1000", "64536", "150", "25", "135", "0", "175", "825"],
        ["1", "%x" % P7, "2", "1", "512", "900", "64636", "94", "16", "92", "0", "110", ""],
        ["1", "%x" % P8, "1", "0", "0", "65500", "36", "1000", "400", "990", "0", "1400", "64100"]])
    check("fp", fp, 70464)

    # --- bare smaps, options --------------------------------------------
    rc, out2, err = run(bare)
    check("bare exit", rc, 0)
    check("bare header", "SHA-256 `%s` (bare smaps file, no host hash)" % sha in out2, True)
    check("bare has no kernel check", "Check against the kernel" in out2, False)
    check("bare has no meta line", "- read " in out2, False)
    check("bare has no arena limit line", "default arena limit" in out2, False)
    check("bare threads", "- thread stack mappings: 3; threads in status: not given (" in out2, True)
    check("bare class table equal", out2.split("\n\n")[2], out.split("\n\n")[2])
    rc, out3, err = run(bare, "--cores", "1")
    check("cores 1", "limit for 1 CPUs is 8, the main arena included, so these 7 heaps belong to between 1 and 7 arenas; at least one arena has 1 or more heaps." in out3, True)
    rc, out3, err = run(bare, "--guard-max-kb", "4", "--maps-csv", ma)
    check("guard max 4: stacks", row(out3, "### Snapshot 1", "thread_stack")[1], "2")
    check("guard max 4: no-access", row(out3, "### Snapshot 1", "anon_noaccess")[1], "10")
    check("default guard max: no-access", row(out2, "### Snapshot 1", "anon_noaccess")[1], "9")
    rc, out3, err = run(bare, "--binary", "other")
    check("other binary", (row(out3, "### Snapshot 1", "binary"), row(out3, "### Snapshot 1", "file_other")[1]), (None, "8"))
    check("file_other with the default name", row(out2, "### Snapshot 1", "file_other")[1], "5")
    # 1 MB windows: a different set of heaps
    small = [(0x100000, 300, "rw-p", "", 200, 200, 190, 50, 0, ""), (0x100000 + 300 * 1024, 724, "---p", "", 0, 0, 0, 0, 0, ""),
             (0x200000, 1024, "rw-p", "", 900, 900, 880, 100, 0, ""),
             (0x400000, 1024, "rw-p", "", 5, 5, 5, 5, 0, ""), (0x500000, 1024, "rw-p", "", 6, 6, 6, 6, 0, ""),
             (0x600000, 1024, "rw-p", "", 7, 7, 7, 7, 0, ""), (0x700000, 2048, "rw-p", "", 7, 7, 7, 7, 0, ""),
             (0xa00000, 4096, "rw-p", "", 9, 9, 9, 9, 0, "")]
    sm = w("small.smaps", smaps_text(small))
    rc, out3, err = run(sm, "--heap-mb", "1", "--cores", "1")
    check("1 MB heaps", "Arena heaps (1 MB windows): 5 found, 4 of them full, 0 sharing" in out3, True)
    check("1 MB arena bound", "these 5 heaps belong to between 1 and 5 arenas; at least one arena has 1 or more heaps" in out3, True)
    many = [(0x100000 * (2 * i + 1), 1024, "rw-p", "", 1, 1, 1, 1, 0, "") for i in range(15)]
    rc, out3, err = run(w("many.smaps", smaps_text(many)), "--heap-mb", "1", "--cores", "1")
    check("15 heaps, limit 8", "limit for 1 CPUs is 8, the main arena included, so these 15 heaps belong to between 1 and 7 arenas; at least one arena has 3 or more heaps." in out3, True)
    rc, out3, err = run(w("many14.smaps", smaps_text(many[:14])), "--heap-mb", "1", "--cores", "1")
    check("14 heaps, limit 8", "these 14 heaps belong to between 1 and 7 arenas; at least one arena has 2 or more heaps." in out3, True)

    rc, out3, err = run(w("noheap.smaps", smaps_text(FIX[:2])), "--cores", "2")
    check("no heaps: no arena limit line", (rc, "Arena heaps (64 MB windows): 0 found" in out3, "default arena limit" in out3), (0, True, False))
    t = snapshot_text(FIX, "2026-01-02T03:04:05Z", 0, 0, 0, 0)
    cut = t.index("#@ status_after")
    rc, out3, err = run(w("novmsize.txt", t[:cut] + t[cut:].replace("VmSize:", "VmOther:", 1)))
    check("a figure read only once is left out", (rc, row(out3, "Check against the kernel", "Size without [vsyscall] / status VmSize"),
                                                  row(out3, "Check against the kernel", "Rss: sum of mappings / status VmRSS") is not None), (0, None, True))

    # --- two snapshots ---------------------------------------------------
    rc, out, err = run(a, b, "--csv", ca, "--heaps-csv", ha)
    check("compare exit", rc, 0)
    exp2 = expected(fix2)
    head, rows = csv_rows(ca)
    check("classes.csv two snapshots", [r[0] for r in rows], ["1"] * 16 + ["2"] * 16)
    for r in rows[16:]:
        e = exp2.get(r[1], [0] * 7)
        check("classes.csv snapshot 2 %s" % r[1], [int(x) for x in r[2:]], e + [e[2] + e[5]])
    check("snapshot 2 heading", "### Snapshot 2" in out, True)
    check("snapshot 2 env warning", "- the process environment has malloc settings, so the default limit may not apply." in out, True)
    check("snapshot 2 limit", "limit for 3 CPUs is 24, the main arena included, so these 7 heaps" in out, True)
    sec = "### Change from snapshot 1 to snapshot 2"
    check("time between", "- time between the two reads: 610 s" in out, True)
    check("delta arena_heap", row(out, sec, "arena_heap"), ["arena_heap", "0", "-64736", "-59863", "-4906", "-64769"])
    check("delta arena_reserve", row(out, sec, "arena_reserve"), ["arena_reserve", "+1", "+64736", "0", "0", "0"])
    check("delta thread_stack", row(out, sec, "thread_stack"), ["thread_stack", "+1", "+8192", "+16", "0", "+16"])
    check("delta anon_other", row(out, sec, "anon_other"), ["anon_other", "0", "0", "-6", "0", "-6"])
    check("delta binary", row(out, sec, "binary"), ["binary", "0", "0", "0", "0", "0"])
    check("delta file_other (none left)", row(out, sec, "file_other"), ["file_other", "-5", "-65552", "-61", "0", "-61"])
    check("delta stack_guard", row(out, sec, "stack_guard"), ["stack_guard", "+1", "+4", "0", "0", "0"])
    check("snapshot 2 VmSwap", row(out.split("### Snapshot 2")[1], "Check against the kernel", "Swap: sum of mappings / status VmSwap")[1:],
          ["1638", "1633", "1637", "outside the two reads by 1 kB"])
    check("delta all", row(out, sec, "all"), ["all", "-2", "-57356", "-59914", "-4906", "-64820"])
    check("heaps both/new/gone", "Arena heaps: 6 in both, 1 new, 1 gone." in out, True)
    check("heaps rose/fell", "- heaps whose Rss+Swap rose: 3 (together +231 kB); fell: 1 (together -65000 kB); unchanged: 4" in out, True)
    check("heaps grew/shrank", "- heaps whose writable part grew: 2 (together +800 kB); shrank: 1 (together -65536 kB)" in out, True)
    part = out.split("Heaps with any change, largest Rss+Swap change first:")[1]
    got = [[c.strip() for c in l.strip("|").split("|")] for l in part.splitlines() if l.startswith("| `")]
    check("heap change rows", got, [
        ["`%x`" % B_, "gone", "-65536", "-60000", "-5000", "-65000"],
        ["`%x`" % A, "both", "+500", "+100", "+50", "+150"],
        ["`%x`" % N14, "new", "+300", "+77", "+3", "+80"],
        ["`%x`" % F, "both", "0", "-30", "+31", "+1"],
        ["`%x`" % C, "both", "0", "-10", "+10", "0"]])
    rc, out3, err = run(bare, a)
    check("no times", "- time between the two reads: not known (no read times in the input)" in out3, True)
    check("identical snapshots", ("Arena heaps: 7 in both, 0 new, 0 gone." in out3, "Heaps with any change" in out3,
                                  "rose: 0 (together 0 kB); fell: 0 (together 0 kB); unchanged: 7" in out3), (True, False, True))

    # --- report -----------------------------------------------------------
    s1 = w("s1.md", "## Findings\n\nhand-written one\n\n\n")
    s2 = w("s2.md", "## Commands\n\nhand-written two")
    rep = os.path.join(T, "R.md")
    rc, out, err = run(a, b, "--report", rep, "--source", "first source", "--source", "second source", "--section", s1, "--section", s2)
    with open(rep) as fh:
        text = fh.read()
    check("report start", text.startswith("# Where the node's memory sits: smaps attribution\n\n## Input\n\n- first source\n- second source\n\n## What the tool found\n\n### Snapshot 1\n"), True)
    check("report holds the output", out.rstrip("\n") in text, True)
    check("report end", text.endswith("| `%x` | both | 0 | -10 | +10 | 0 |\n\n## Findings\n\nhand-written one\n\n## Commands\n\nhand-written two\n" % C), True)
    rc, out, err = run(a, "--report", rep)
    with open(rep) as fh:
        text = fh.read()
    check("report without sources", text.startswith("# Where the node's memory sits: smaps attribution\n\n## What the tool found\n\n### Snapshot 1\n"), True)

    # --- refused input ----------------------------------------------------
    good = smaps_text(FIX[:2])
    cases = [
        ("text before the first mapping", "Size: 4 kB\n" + good, 2, "line 1: text before the first mapping"),
        ("not a smaps line", good + "hello there\n", 2, "line 21: not a smaps line"),
        ("reversed range", good.replace("10000000-10019000", "10019000-10000000"), 2, "line 1: empty or reversed range"),
        ("empty range", good.replace("10000000-10019000", "10000000-10000000"), 2, "line 1: empty or reversed range"),
        ("overlap", good.replace("10019000-1001b000", "10018000-1001a000"), 2, "line 11: mapping overlaps or is out of order"),
        ("missing field", good.replace("Swap:                  1 kB\n", ""), 2, "line 11: mapping without Swap"),
        ("field twice", good.replace("Swap:                  1 kB\n", "Swap:                  1 kB\nSwap:                  1 kB\n"), 2, "line 18: Swap given twice"),
        ("size mismatch", good.replace("Size:                  8 kB", "Size:                 12 kB"), 2, "line 11: Size does not match the address range"),
        ("number without kB is not a field", good.replace("Rss:                   8 kB", "Rss:                   8"), 2, "line 11: mapping without Rss"),
        ("no mappings", "", 2, "no mappings found"),
    ]
    for name, text, want_rc, want_err in cases:
        rc, out, err = run(w("bad.smaps", text))
        check("refused: %s" % name, (rc, out, err.strip().endswith(want_err)), (want_rc, "", True))
    t = snapshot_text(FIX[:2], "2026-01-02T03:04:05Z", 0, 0, 0, 0)
    bad = t + "hello there\n"
    bad = bad.replace(hashlib.sha256(smaps_text(FIX[:2]).encode()).hexdigest(), hashlib.sha256((smaps_text(FIX[:2]) + "hello there\n").encode()).hexdigest())
    bad = bad.replace("#@ smaps_lines\n20\n", "#@ smaps_lines\n21\n")
    rc, out, err = run(w("badsnap.txt", bad))
    check("line numbers count from the top of a snapshot file", (rc, err.strip().endswith("line %d: not a smaps line" % bad.count("\n"))), (2, True))
    check("touching ranges are accepted", run(w("touch.smaps", good))[0], 0)
    rc, out, err = run(w("badsha.txt", snapshot_text(FIX, "2026-01-02T03:04:05Z", 0, 0, 0, 0, sha="0" * 64)))
    check("hash differs", (rc, out, "smaps hash differs" in err), (3, "", True))
    rc, out, err = run(w("badlines.txt", snapshot_text(FIX, "2026-01-02T03:04:05Z", 0, 0, 0, 0, lines=n_lines + 1)))
    check("line count differs", (rc, out, "smaps line count differs" in err), (3, "", True))
    rc, out, err = run(w("nosec.txt", "#@ meta\ncores 2\n"))
    check("no smaps section", (rc, "no '#@ smaps' section" in err), (2, True))
    rc, out, err = run(os.path.join(T, "missing.txt"))
    check("missing file", (rc, out), (2, ""))
    rc, out, err = run(a, b, bare)
    check("three snapshots", (rc, out), (2, ""))
    rc, out, err = run(a, "--heap-mb", "0")
    check("heap size 0", (rc, out), (2, ""))
    rc, out, err = run()
    check("no arguments", (rc, out), (2, ""))
    with open(os.path.join(T, "bin.txt"), "wb") as fh:
        fh.write(b"\xff\xfe\x00")
    rc, out, err = run(os.path.join(T, "bin.txt"))
    check("not text", (rc, out, "not UTF-8 text" in err), (2, "", True))

    # --- pct1 -------------------------------------------------------------
    sys.path.insert(0, os.path.dirname(TOOL))
    import importlib.util
    spec = importlib.util.spec_from_file_location("tool", TOOL)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    for n, d, want in ((1, 3, "33.3"), (2, 3, "66.7"), (1, 2000, "0.1"), (1, 2001, "0.0"), (0, 5, "0.0"), (5, 5, "100.0"),
                       (1, 0, "n/a"), (999, 1000, "99.9"), (9995, 10000, "100.0"), (9994, 10000, "99.9")):
        check("pct1 %d/%d" % (n, d), tool.pct1(n, d), want)
    check("signed", (tool.signed(0), tool.signed(5), tool.signed(-5)), ("0", "+5", "-5"))


if __name__ == "__main__":
    sys.exit(main())
