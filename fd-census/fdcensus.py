#!/usr/bin/env python3
"""fd-census analyzer: what file descriptors a node holds, how far it is from its
open-files limit, and how they change between samples.

Input: the text printed by host-collect.sh.  Use: python3 fdcensus.py collect.txt
Output: key=value lines (window, limit, kind, total, headroom, file, interval,
churn, sockets, epoll, host, check, verdict).  Exit 0 when the verdict is OK,
1 when it is WARN, 2 when it is UNKNOWN, 3 when the input cannot be used.
Python standard library only.  Reads one file, writes nothing.
"""
import sys

VERSION = "1.0"
HEADROOM_WARN_PCT = 50   # peak descriptors as a share of the soft limit
GROWTH_MAX = 8           # rise of the total from first to last sample
OTHER_SPAN_MAX = 4       # change of (socket descriptors - peers) inside the run
RACE_MAX = 2             # descriptors that may change while one sample is read
HOST_WARN_PCT = 50       # host file table: allocated as a share of file-max
KIND_ORDER = ["socket", "file", "delfile", "pipe", "eventpoll", "eventfd", "timerfd", "chr", "dir"]


def ratio(n, d, places):
    """n/d rounded half up to `places` decimals, by integer arithmetic; '-' when d is 0."""
    if d == 0:
        return "-"
    neg = (n < 0) != (d < 0)
    n, d = abs(n), abs(d)
    q = (2 * n * 10 ** places + d) // (2 * d)
    s = "%d" % q if places == 0 else "%d.%0*d" % (q // 10 ** places, places, q % 10 ** places)
    return "-" + s if neg and q else s


def kv(words):
    out = {}
    for w in words:
        if "=" in w:
            k, v = w.split("=", 1)
            out[k] = v
    return out


def num(s):
    return int(s) if s is not None and s.isdigit() else None


def parse(text):
    run = {"begin": None, "before": None, "after": None, "end": False, "samples": [], "bad": 0}
    cur = None
    for raw in text.splitlines():
        w = raw.split()
        if not w:
            continue
        t = w[0]
        if t == "@begin":
            run["begin"] = kv(w[1:])
        elif t == "@container" and len(w) >= 2:
            run["before" if w[1] == "before" else "after"] = " ".join(w[2:])
        elif t == "@end":
            run["end"] = True
        elif t == "@sample" and len(w) >= 3:
            cur = {"i": num(w[1]), "t_ns": num(kv(w[2:]).get("t_ns")), "lim": None, "st": {}, "nr": None,
                   "fds": [], "gone": 0, "n": None, "listed": False, "ep": {}, "e": [], "s": None,
                   "s_noino": 0, "led": None, "peers": None}
            run["samples"].append(cur)
        elif cur is None:
            run["bad"] += 1
        elif t == "lim":
            d = kv(w[1:])
            if "soft" in d and "hard" in d:
                cur["lim"] = (d["soft"], d["hard"])
        elif t == "st":
            cur["st"] = kv(w[1:])
        elif t == "nr":
            d = kv(w[1:])
            if num(d.get("alloc")) is not None:
                cur["nr"] = d
        elif t == "f" and len(w) >= 5:
            # the name is the rest of the line; it is empty for the root directory
            cur["fds"].append({"fd": w[1], "kind": w[2], "id": w[3], "flags": w[4], "name": " ".join(w[5:]) or "/"})
        elif t == "gone":
            cur["gone"] += 1
        elif t == "n":
            d = kv(w[1:])
            if num(d.get("first")) is not None and num(d.get("second")) is not None:
                cur["n"] = (int(d["first"]), int(d["second"]))
                cur["listed"] = True
        elif t == "ep" and len(w) >= 3:
            cur["ep"][w[1]] = w[2]
        elif t == "e" and len(w) >= 4:
            cur["e"].append((w[1], w[2], w[3]))
        elif t == "s":
            if len(w) >= 4:
                if cur["s"] is None:
                    cur["s"] = []
                if w[1] == "-":
                    cur["s_noino"] += 1
                cur["s"].append((w[1], w[2] + "/" + w[3]))
        elif t == "led" and len(w) >= 2:
            cur["led"] = num(w[1])
            cur["peers"] = num(kv(w[2:]).get("peers"))
        else:
            run["bad"] += 1
    return run


def key(f):
    """What makes a descriptor the same descriptor in the next sample."""
    return (f["fd"], f["kind"], f["id"])


def stats(vals):
    return "first=%d last=%d min=%d max=%d mean=%s" % (
        vals[0], vals[-1], min(vals), max(vals), ratio(sum(vals), len(vals), 2))


def analyze(run):
    out = []
    checks = []

    def check(name, grade, detail):
        checks.append((name, grade, detail))

    S = run["samples"]
    if not S:
        return ["error no samples"], 3
    n_exp = num((run["begin"] or {}).get("n"))
    t0, t1 = S[0]["t_ns"], S[-1]["t_ns"]
    elapsed = ratio(t1 - t0, 10 ** 9, 3) if t0 is not None and t1 is not None else "-"
    l0, l1 = S[0]["led"], S[-1]["led"]
    ledgers = l1 - l0 if l0 is not None and l1 is not None else None
    numbered = [s["i"] for s in S] == list(range(1, len(S) + 1))
    complete = bool(run["begin"]) and run["end"] and n_exp == len(S) and numbered and run["bad"] == 0
    out.append("fdcensus version=%s" % VERSION)
    out.append("window samples=%d expected=%s elapsed_s=%s ledgers=%s unparsed_lines=%d" % (
        len(S), n_exp if n_exp is not None else "-", elapsed, ledgers if ledgers is not None else "-", run["bad"]))
    check("run_complete", "OK" if complete else "WARN",
          "samples=%d expected=%s begin=%s end=%s numbered=%s unparsed_lines=%d" % (
              len(S), n_exp if n_exp is not None else "-", "yes" if run["begin"] else "no",
              "yes" if run["end"] else "no", "yes" if numbered else "no", run["bad"]))
    b, a = run["before"], run["after"]
    out.append("container same=%s" % ("-" if not b or not a else "yes" if a == b else "no"))
    if not b or not a:
        check("container_unchanged", "UNKNOWN", "before or after line missing")
    else:
        check("container_unchanged", "OK" if a == b else "WARN", "before and after lines %s" % ("equal" if a == b else "differ"))

    # the listing itself
    listed = [s for s in S if s["listed"]]
    all_listed = len(listed) == len(S)
    unstable = [s["i"] for s in listed if s["gone"] or s["n"][0] != s["n"][1] or s["n"][0] != len(s["fds"]) + s["gone"]]
    if not all_listed:
        check("listing_stable", "UNKNOWN", "samples_without_listing=%d" % (len(S) - len(listed)))
    else:
        check("listing_stable", "OK" if not unstable else "WARN",
              "samples_changed_while_read=%d gone_lines=%d" % (len(unstable), sum(s["gone"] for s in S)))

    # limits
    lims = [s["lim"] for s in S]
    have_lim = all(x is not None for x in lims)
    changes = sum(1 for i in range(1, len(S)) if lims[i] != lims[i - 1]) if have_lim else None
    fdsizes = [num(s["st"].get("fdsize")) for s in S]
    nr_open = S[-1]["nr"].get("nr_open", "-") if S[-1]["nr"] else "-"
    soft = lims[-1][0] if have_lim else "-"
    hard = lims[-1][1] if have_lim else "-"
    out.append("limit soft=%s hard=%s changes=%s fdsize_max=%s nr_open=%s" % (
        soft, hard, changes if changes is not None else "-",
        max(x for x in fdsizes if x is not None) if any(x is not None for x in fdsizes) else "-", nr_open))
    if not have_lim:
        check("limit_read", "UNKNOWN", "samples_without_limit=%d" % sum(1 for x in lims if x is None))
    else:
        check("limit_read", "OK" if changes == 0 else "WARN", "soft=%s hard=%s changes=%d" % (soft, hard, changes))

    # counts per kind and in total
    totals = [len(s["fds"]) for s in listed]
    kinds = []
    for s in listed:
        for f in s["fds"]:
            if f["kind"] not in kinds:
                kinds.append(f["kind"])
    kinds.sort(key=lambda k: (KIND_ORDER.index(k) if k in KIND_ORDER else len(KIND_ORDER), k))
    per_kind = {}
    for k in kinds:
        per_kind[k] = [sum(1 for f in s["fds"] if f["kind"] == k) for s in listed]
        out.append("kind name=%s %s" % (k, stats(per_kind[k])))
    peak = None
    if listed:
        peak = max(totals)
        peak_i = listed[totals.index(peak)]["i"]
        out.append("total %s peak_sample=%s" % (stats(totals), peak_i))
    soft_n, hard_n = num(soft), num(hard)
    if peak is None or not all_listed or not have_lim or soft_n is None or soft_n == 0:
        out.append("headroom peak=%s soft=%s used_pct=- free=-" % (peak if peak is not None else "-", soft))
        check("headroom", "UNKNOWN", "peak=%s soft=%s" % (peak if peak is not None else "-", soft))
    else:
        used_bp = (2 * peak * 10000 + soft_n) // (2 * soft_n)   # hundredths of a percent, half up
        out.append("headroom peak=%d soft=%d used_pct=%s free=%d hard_used_pct=%s" % (
            peak, soft_n, ratio(peak * 100, soft_n, 2), soft_n - peak,
            ratio(peak * 100, hard_n, 2) if hard_n else "-"))
        check("headroom", "OK" if used_bp < HEADROOM_WARN_PCT * 100 else "WARN",
              "used_pct=%s limit_pct=%d" % (ratio(peak * 100, soft_n, 2), HEADROOM_WARN_PCT))
    names = []
    for s in listed:
        for f in s["fds"]:
            if f["kind"] in ("file", "delfile") and (f["kind"], f["name"]) not in names:
                names.append((f["kind"], f["name"]))
    for kd, nm in sorted(names):
        v = [sum(1 for f in s["fds"] if f["kind"] == kd and f["name"] == nm) for s in listed]
        out.append("file kind=%s name=%s first=%d last=%d min=%d max=%d" % (kd, nm.replace(" ", "_"), v[0], v[-1], min(v), max(v)))

    # descriptors opened and closed between samples
    opened_t = closed_t = reused_t = 0
    by_kind = {}
    pairs = 0
    for i in range(1, len(S)):
        p, c = S[i - 1], S[i]
        if not (p["listed"] and c["listed"]):
            out.append("interval i=%s opened=- closed=-" % c["i"])
            continue
        pairs += 1
        pk = {key(f): f for f in p["fds"]}
        ck = {key(f): f for f in c["fds"]}
        op = [ck[k] for k in ck if k not in pk]
        cl = [pk[k] for k in pk if k not in ck]
        reused = len({f["fd"] for f in op} & {f["fd"] for f in cl})
        for f in op:
            by_kind.setdefault(f["kind"], [0, 0])[0] += 1
        for f in cl:
            by_kind.setdefault(f["kind"], [0, 0])[1] += 1
        opened_t += len(op)
        closed_t += len(cl)
        reused_t += reused
        out.append("interval i=%s opened=%d closed=%d reused_numbers=%d total=%d" % (c["i"], len(op), len(cl), reused, len(c["fds"])))
    if pairs:
        out.append("churn opened=%d closed=%d net=%d reused_numbers=%d intervals=%d opened_per_ledger=%s" % (
            opened_t, closed_t, opened_t - closed_t, reused_t, pairs,
            ratio(opened_t, ledgers, 3) if ledgers and pairs == len(S) - 1 else "-"))
        for k in sorted(by_kind, key=lambda k: (KIND_ORDER.index(k) if k in KIND_ORDER else len(KIND_ORDER), k)):
            out.append("churnkind kind=%s opened=%d closed=%d" % (k, by_kind[k][0], by_kind[k][1]))
    if len(listed) < 2 or not all_listed:
        check("growth", "UNKNOWN", "samples_with_listing=%d" % len(listed))
    else:
        rise = totals[-1] - totals[0]
        check("growth", "OK" if rise <= GROWTH_MAX else "WARN", "last_minus_first=%d limit=%d" % (rise, GROWTH_MAX))

    # sockets against peers
    sock = per_kind.get("socket", [0] * len(listed))
    peers = [s["peers"] for s in S]
    if all_listed and all(p is not None for p in peers):
        other = [sock[i] - peers[i] for i in range(len(S))]
        out.append("sockets fds_min=%d fds_max=%d peers_min=%d peers_max=%d other_min=%d other_max=%d" % (
            min(sock), max(sock), min(peers), max(peers), min(other), max(other)))
        ok = min(other) >= 0 and max(other) - min(other) <= OTHER_SPAN_MAX
        check("sockets_vs_peers", "OK" if ok else "WARN",
              "other_min=%d other_max=%d span_limit=%d" % (min(other), max(other), OTHER_SPAN_MAX))
    else:
        out.append("sockets fds_min=%s fds_max=%s peers_min=- peers_max=- other_min=- other_max=-" % (
            min(sock) if listed else "-", max(sock) if listed else "-"))
        check("sockets_vs_peers", "UNKNOWN", "samples_without_peers=%d samples_without_listing=%d" % (
            sum(1 for p in peers if p is None), len(S) - len(listed)))

    # the namespace's socket list against the node's socket descriptors
    have_s = all(s["s"] is not None for s in S)
    noino = sum(s["s_noino"] for s in S)
    if have_s and all_listed:
        classes = []
        for s in S:
            for _, c in s["s"]:
                if c not in classes:
                    classes.append(c)
        for c in sorted(classes):
            v = [sum(1 for _, x in s["s"] if x == c) for s in S]
            own = []
            for s in S:
                mine = {f["id"] for f in s["fds"] if f["kind"] == "socket"}
                own.append(sum(1 for ino, x in s["s"] if x == c and ino in mine))
            out.append("sockclass class=%s listed_min=%d listed_max=%d held_min=%d held_max=%d" % (c, min(v), max(v), min(own), max(own)))
        nl, ln = [], []
        for s in S:
            mine = {f["id"] for f in s["fds"] if f["kind"] == "socket"}
            seen = {ino for ino, _ in s["s"]}
            nl.append(len(mine - seen))
            ln.append(sum(1 for ino, _ in s["s"] if ino not in mine))
        out.append("socklist fd_not_listed_max=%d listed_not_fd_min=%d listed_not_fd_max=%d lines_without_inode=%d" % (max(nl), min(ln), max(ln), noino))
        if noino:
            check("socket_listing", "UNKNOWN", "lines_without_inode=%d" % noino)
        else:
            check("socket_listing", "OK" if max(nl) <= RACE_MAX else "WARN", "fd_not_listed_max=%d limit=%d" % (max(nl), RACE_MAX))
    else:
        out.append("socklist fd_not_listed_max=- listed_not_fd_min=- listed_not_fd_max=- lines_without_inode=%d" % noino)
        check("socket_listing", "UNKNOWN", "samples_without_socket_list=%d samples_without_listing=%d" % (
            sum(1 for s in S if s["s"] is None), len(S) - len(listed)))

    # epoll registrations
    sets = [sum(1 for f in s["fds"] if f["kind"] == "eventpoll") for s in S]
    ep_missing = sum(1 for s in S for f in s["fds"] if f["kind"] == "eventpoll" and s["ep"].get(f["fd"]) != "ok")
    if all_listed and min(sets) > 0 and ep_missing == 0:
        reg, stale, unreg = [], [], []
        for s in S:
            fds = {f["fd"] for f in s["fds"]}
            tf = {t for _, t, _ in s["e"]}
            reg.append(len(s["e"]))
            stale.append(len(tf - fds))
            unreg.append(sum(1 for f in s["fds"] if f["kind"] == "socket" and f["fd"] not in tf))
        out.append("epoll sets_min=%d sets_max=%d registered_min=%d registered_max=%d not_open_max=%d sockets_unregistered_min=%d sockets_unregistered_max=%d" % (
            min(sets), max(sets), min(reg), max(reg), max(stale), min(unreg), max(unreg)))
        check("epoll", "OK" if max(stale) <= RACE_MAX else "WARN", "registered_but_not_open_max=%d limit=%d" % (max(stale), RACE_MAX))
    else:
        out.append("epoll sets_min=%s sets_max=%s registered_min=- registered_max=- not_open_max=-" % (
            min(sets) if all_listed else "-", max(sets) if all_listed else "-"))
        check("epoll", "UNKNOWN", "epoll_descriptors_min=%s without_fdinfo=%d" % (min(sets) if all_listed else "-", ep_missing))

    # deleted files still open
    if not all_listed:
        check("deleted_files", "UNKNOWN", "samples_without_listing=%d" % (len(S) - len(listed)))
    else:
        dmax = max(per_kind.get("delfile", [0]))
        check("deleted_files", "OK" if dmax == 0 else "WARN", "deleted_but_open_max=%d" % dmax)

    # the host's file table
    nrs = [s["nr"] for s in S]
    if all(x is not None for x in nrs):
        al = [int(x["alloc"]) for x in nrs]
        mx = num(nrs[-1].get("max"))
        share = "-"
        if all_listed:
            share = ratio(totals[-1] * 100, al[-1], 2)
        out.append("host alloc_first=%d alloc_last=%d alloc_min=%d alloc_max=%d file_max=%s node_share_last_pct=%s" % (
            al[0], al[-1], min(al), max(al), mx if mx is not None else "-", share))
        if not mx:
            check("host_table", "UNKNOWN", "file_max not read")
        else:
            check("host_table", "OK" if max(al) * 100 < HOST_WARN_PCT * mx else "WARN",
                  "alloc_max=%d file_max=%d limit_pct=%d" % (max(al), mx, HOST_WARN_PCT))
    else:
        out.append("host alloc_first=- alloc_last=- alloc_min=- alloc_max=- file_max=- node_share_last_pct=-")
        check("host_table", "UNKNOWN", "samples_without_file_nr=%d" % sum(1 for x in nrs if x is None))

    for name, grade, detail in checks:
        out.append("check name=%s grade=%s %s" % (name, grade, detail))
    g = [c[1] for c in checks]
    verdict = "WARN" if "WARN" in g else "UNKNOWN" if "UNKNOWN" in g else "OK"
    out.append("verdict %s ok=%d warn=%d unknown=%d" % (verdict, g.count("OK"), g.count("WARN"), g.count("UNKNOWN")))
    return out, {"OK": 0, "WARN": 1, "UNKNOWN": 2}[verdict]


def main(argv):
    if len(argv) != 2:
        sys.stderr.write("use: python3 fdcensus.py collect.txt\n")
        return 3
    with open(argv[1], encoding="utf-8", errors="replace") as fh:
        lines, code = analyze(parse(fh.read()))
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
