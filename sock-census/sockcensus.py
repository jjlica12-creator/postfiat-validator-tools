#!/usr/bin/env python3
"""sock-census analyzer: reads the output of host-collect.py and says, for the
network namespace of one container, which sockets exist, which process holds
each, and whether the kernel's own counters agree with the list.

Use:  python3 sockcensus.py collect.txt [--expect-wild 2559,51235] [--outside-comm dockerd]
Exit: 0 every check OK, 1 at least one WARN, 2 at least one UNKNOWN, 3 cannot read.
Output: one `key=value` line per sample, socket, holder, listener and check.
"""
import sys

VERSION = "1.0.0"
CHECKS = ("inputs", "restart", "holders", "outside", "shared", "wildcard", "sockstat", "nodefds",
          "unlisted", "coverage")
# figure counted from the socket list, the kernel counter it must equal
PAIRS = (("tcp4", "tcp_inuse"), ("tcp6", "tcp6_inuse"), ("udp4", "udp_inuse"), ("udp6", "udp6_inuse"),
         ("raw4", "raw_inuse"), ("raw6", "raw6_inuse"), ("tw", "tcp_tw"), ("estab", "curr"))
ESTAB_STATES = ("ESTAB", "CLOSE-WAIT")
EXTRA_SOURCES = ("netlink", "unix", "packet")
SAMPLE_TAGS = ("p", "s4", "s6", "t")


def num(v):
    return int(v) if v is not None and v.isdigit() else None


def parse(text):
    D = {"begin": None, "ns": None, "before": None, "after": None, "labels": None, "end": False,
         "error": False, "stray": 0, "samples": []}
    cur = None
    for line in text.splitlines():
        p = line.split()
        if not p:
            continue
        tag = p[0]
        a = dict(t.split("=", 1) for t in p[1:] if "=" in t)
        if tag == "@begin":
            D["begin"] = a
        elif tag == "@ns":
            D["ns"] = a
        elif tag == "@labels":
            D["labels"] = a
        elif tag == "@container" and len(p) > 1 and p[1] in ("before", "after"):
            D[p[1]] = a
        elif tag == "@end":
            D["end"] = True
        elif tag == "@error":
            D["error"] = True
        elif tag == "@sample":
            cur = {"i": a.get("i"), "t0": num(a.get("t_ns")), "t1": None, "k": [], "x": []}
            D["samples"].append(cur)
        elif tag == "@done":
            if cur is not None and a.get("i") == cur["i"]:
                cur["t1"] = num(a.get("t_ns"))
            cur = None
        elif cur is None:
            D["stray"] += 1
        elif tag == "k":
            a["h"] = []
            cur["k"].append(a)
        elif tag == "h":
            if cur["k"] and cur["k"][-1].get("ino") == a.get("ino"):
                cur["k"][-1]["h"].append(a)
            else:
                cur["x"].append("holder-line")
        elif tag == "x":
            cur["x"].append(a.get("what", "?"))
        elif tag in SAMPLE_TAGS:
            cur[tag] = a
        else:
            cur["x"].append("line")
    return D


def is_listener(k):
    return k.get("state") == "LISTEN" or (k.get("state") == "UNCONN" and k.get("proto") in ("udp", "raw"))


def is_outside(h):
    """1 when the holder is outside the container, 0 inside, None when not known."""
    c, p = h.get("cgroup"), h.get("pidns")
    if c == "0" or p == "0":
        return 1
    if c == "1" and p == "1":
        return 0
    return None


def figures(s, prev):
    """Everything counted for one complete sample; None where an input is missing."""
    f = {"i": s["i"]}
    x = s["x"]
    have_ss = "ss" not in x and "line" not in x
    have_extra = not any(e in x for e in EXTRA_SOURCES)
    p = s.get("p")
    scan = (p is not None and "proc" not in x and "holder-line" not in x and num(p.get("denied")) == 0
            and num(p.get("nodefds")) is not None
            and all(num(k.get("holders")) == len(k["h"]) for k in s["k"]))
    f["have"] = {"ss": have_ss, "extra": have_extra, "scan": scan}
    ks = s["k"]
    live = [k for k in ks if k.get("state") != "TIME-WAIT"]
    for fam in ("4", "6"):
        for proto in ("tcp", "udp", "raw"):
            f[proto + fam] = sum(1 for k in live if k.get("fam") == fam and k.get("proto") == proto)
    f["other"] = sum(1 for k in live if k.get("fam") not in ("4", "6"))
    f["tw"] = len(ks) - len(live)
    f["listed"] = len(live)
    f["estab"] = sum(1 for k in live if k.get("proto") == "tcp" and k.get("state") in ESTAB_STATES)
    f["noino"] = sum(1 for k in live if k.get("ino") == "0")
    f["sub"] = sum(1 for k in live if k.get("sub") == "1")
    f["mptcp"] = sum(1 for k in live if k.get("proto") == "mptcp")
    f["noholder"] = sum(1 for k in live if k.get("ino") != "0" and k.get("sub") != "1" and not k["h"])
    f["shared"] = sum(1 for k in live if len(k["h"]) >= 2)
    out = [k for k in live if any(is_outside(h) == 1 for h in k["h"])]
    f["outside"] = len(out)
    f["flags_known"] = all(is_outside(h) is not None for k in live for h in k["h"])
    f["wild"] = sum(1 for k in live if is_listener(k) and k.get("l") == "wild")
    f["nodeheld"] = sum(num(h.get("fds")) or 0 for k in live for h in k["h"] if h.get("who") == "node")
    for key in ("scanned", "gone", "denied", "nodefds", "nsprocs", "nl_kernel"):
        f[key] = num(p.get(key)) if p is not None else None
    s4, s6, t = s.get("s4") or {}, s.get("s6") or {}, s.get("t") or {}
    kern = dict(s4)
    kern.update(s6)
    kern.update(t)
    f["kern"] = {name: num(kern.get(name)) for _, name in PAIRS}
    f["used"] = num(s4.get("sockets_used"))
    f["have"]["stat"] = all(f["kern"][n] is not None for _, n in PAIRS[:7]) and f["used"] is not None
    f["have"]["snmp"] = all(num(t.get(n)) is not None for n in ("active", "passive", "fails", "resets", "curr"))
    f["snmp"] = {n: num(t.get(n)) for n in ("active", "passive", "fails", "resets")}
    f["unlisted"] = f["used"] - f["listed"] if f["used"] is not None else None
    f["differ"] = [(a, f[a], f["kern"][b]) for a, b in PAIRS if f["kern"][b] is not None and f[a] != f["kern"][b]]
    conn = set(k.get("ino") for k in live if k.get("proto") == "tcp" and k.get("state") != "LISTEN"
               and k.get("ino") != "0")
    f["conn"] = conn
    f["new"] = len(conn - prev) if prev is not None else 0
    f["closed"] = len(prev - conn) if prev is not None else 0
    return f


def who_key(w):
    return (0, 0) if w == "node" else (1, int(w[1:])) if w[1:].isdigit() else (2, 0)


def analyze(text, expect_wild=(), outside_comm=("dockerd",)):
    D = parse(text)
    out = []

    def line(tag, pairs):
        out.append(tag + " " + " ".join("%s=%s" % (k, "-" if v is None else v) for k, v in pairs))

    out.append("sockcensus version=%s" % VERSION)
    complete = [s for s in D["samples"] if s["t1"] is not None]
    F = []
    prev = None
    for s in complete:
        F.append(figures(s, prev))
        prev = F[-1]["conn"]
    n = len(F)
    b = D["begin"] or {}
    declared = num(b.get("samples"))
    window = None
    if n >= 2 and complete[0]["t0"] is not None and complete[-1]["t0"] is not None:
        window = "%.3f" % ((complete[-1]["t0"] - complete[0]["t0"]) / 1e9)
    xlines = sum(len(s["x"]) for s in D["samples"]) + D["stray"]
    lab = D["labels"] or {}
    line("run", (("declared", declared), ("started", len(D["samples"])), ("complete", n),
                 ("interval_s", b.get("interval_s")), ("window_s", window), ("xlines", xlines),
                 ("ended", int(D["end"])), ("peers", lab.get("peers")), ("others", lab.get("others"))))
    be, af = D["before"], D["after"]
    cs = None
    if be is not None and af is not None and all(v.get(k) for v in (be, af) for k in ("StartedAt", "RestartCount")):
        cs = int(be["StartedAt"] == af["StartedAt"] and be["RestartCount"] == af["RestartCount"])
    line("container", (("same", cs), ("before_started", (be or {}).get("StartedAt")),
                       ("before_restarts", (be or {}).get("RestartCount")),
                       ("after_started", (af or {}).get("StartedAt")),
                       ("after_restarts", (af or {}).get("RestartCount"))))
    ns = D["ns"] or {}
    line("ns", (("node_comm", ns.get("node_comm")), ("shares_host_net", ns.get("shares_host_net"))))
    for f in F:
        line("sample", [("i", f["i"])] + [(k, f[k]) for k in (
            "listed", "tcp4", "tcp6", "udp4", "udp6", "raw4", "raw6", "mptcp", "sub", "other", "tw", "estab", "noino",
            "noholder", "outside", "shared", "wild", "nodeheld", "nodefds", "used", "unlisted")]
            + [("k_" + a, f["kern"][bn]) for a, bn in PAIRS] + [("differ", len(f["differ"]))]
            + [(k, f[k]) for k in ("scanned", "gone", "denied", "nsprocs", "nl_kernel", "new", "closed")])

    # one row per socket inode over the whole run
    rows = {}
    order = []
    for idx, s in enumerate(complete, 1):
        for k in s["k"]:
            ino = k.get("ino")
            if ino == "0" or k.get("state") == "TIME-WAIT":
                continue
            key = (ino, k.get("proto") == "mptcp")
            r = rows.get(key)
            if r is None:
                r = {"k": k, "states": [], "seen": 0, "first": idx, "last": idx, "h": {}, "flags": set(),
                     "maxh": 0, "unexp": False}
                rows[key] = r
                order.append(key)
            if k.get("state") not in r["states"]:
                r["states"].append(k.get("state"))
            r["seen"] += 1
            r["last"] = idx
            r["maxh"] = max(r["maxh"], len(k["h"]))
            outs = [h for h in k["h"] if is_outside(h) == 1]
            if outs and not ((k.get("l") == "dockerdns" or k.get("proto") == "netlink")
                             and all(h.get("comm") in outside_comm for h in outs)):
                r["unexp"] = True
            for h in k["h"]:
                r["flags"].add(is_outside(h))
                w = h.get("who", "?")
                old = r["h"].get(w)
                if old is None or (num(h.get("fds")) or 0) > (num(old.get("fds")) or 0):
                    r["h"][w] = h
    holders = {}
    horder = []
    listeners = []
    for nrow, key in enumerate(order, 1):
        ino = key[0]
        r = rows[key]
        k = r["k"]
        hs = [r["h"][w] for w in sorted(r["h"], key=who_key)]
        flags = r["flags"]
        inside = ("sub" if k.get("sub") == "1" else "none") if not hs else 0 if 1 in flags else None if None in flags else 1
        line("socket", (("n", nrow), ("ino", ino), ("fam", k.get("fam")), ("proto", k.get("proto")),
                        ("sub", k.get("sub")), ("state", "/".join(r["states"])), ("l", k.get("l")), ("lport", k.get("lport")),
                        ("r", k.get("r")), ("rport", k.get("rport")), ("seen", r["seen"]),
                        ("first", r["first"]), ("last", r["last"]),
                        ("holders", ",".join("%s:%s:%s" % (h.get("who"), h.get("comm"), h.get("fds")) for h in hs) or "none"),
                        ("inside", inside)))
        kind = "listeners" if is_listener(k) else "connected" if k.get("fam") in ("4", "6") else "other"
        for h in hs:
            w = h.get("who", "?")
            if w not in holders:
                holders[w] = {"h": h, "sockets": 0, "listeners": 0, "connected": 0, "other": 0}
                horder.append(w)
            holders[w]["sockets"] += 1
            holders[w][kind] += 1
        if kind == "listeners":
            listeners.append((k, hs, inside, r["seen"]))
    for w in sorted(horder, key=who_key):
        e = holders[w]
        h = e["h"]
        o = is_outside(h)
        line("holder", (("who", w), ("comm", h.get("comm")), ("sockets", e["sockets"]),
                        ("inside", None if o is None else 1 - o), ("netns", h.get("netns")),
                        ("pidns", h.get("pidns")), ("cgroup", h.get("cgroup")), ("listeners", e["listeners"]),
                        ("connected", e["connected"]), ("other", e["other"])))
    for k, hs, inside, seen in listeners:
        line("listener", (("proto", k.get("proto")), ("fam", k.get("fam")), ("l", k.get("l")),
                          ("lport", k.get("lport")), ("who", ",".join(h.get("who", "?") for h in hs) or "none"),
                          ("comm", ",".join(h.get("comm", "?") for h in hs) or "none"), ("inside", inside),
                          ("seen", seen)))

    G = {}

    def need(*sources):
        """None when every complete sample has the inputs, else the UNKNOWN detail."""
        if n == 0:
            return "no_complete_sample=1"
        miss = sum(1 for f in F if not all(f["have"][s] for s in sources))
        return "samples_without_input=%d" % miss if miss else None

    # inputs
    ok = (D["begin"] is not None and D["ns"] is not None and D["end"] and not D["error"]
          and declared is not None and n == declared and len(D["samples"]) == declared and xlines == 0)
    G["inputs"] = ("OK" if ok else "UNKNOWN", "declared=%s complete=%d xlines=%d ended=%d"
                   % ("-" if declared is None else declared, n, xlines, int(D["end"])))
    # restart
    G["restart"] = ("UNKNOWN" if cs is None else "OK" if cs == 1 else "WARN", "same=%s" % ("-" if cs is None else cs))
    # holders
    u = need("ss", "extra", "scan")
    if u:
        G["holders"] = ("UNKNOWN", u)
    else:
        bad = sum(f["noholder"] for f in F)
        G["holders"] = ("WARN" if bad else "OK", "unheld=%d kernel_only=%d listed=%d"
                        % (bad, sum(f["noino"] for f in F), sum(f["listed"] for f in F)))
    # outside
    u = need("ss", "extra", "scan")
    if u is None and not all(f["flags_known"] for f in F):
        u = "holder_flags_unknown=1"
    if u:
        G["outside"] = ("UNKNOWN", u)
    else:
        exp, unexp = set(), set()
        for key in order:
            r = rows[key]
            if 1 in r["flags"]:
                (unexp if r["unexp"] else exp).add(key)
        G["outside"] = ("WARN" if unexp else "OK", "outside=%d expected=%d unexpected=%d"
                        % (len(exp) + len(unexp), len(exp), len(unexp)))
    # shared
    u = need("ss", "extra", "scan")
    if u:
        G["shared"] = ("UNKNOWN", u)
    else:
        sh = [key for key in order if rows[key]["maxh"] >= 2]
        G["shared"] = ("WARN" if sh else "OK", "shared=%d" % len(sh))
    # wildcard
    u = need("ss")
    if u:
        G["wildcard"] = ("UNKNOWN", u)
    else:
        wl = sorted(set((k.get("proto"), k.get("lport")) for s in complete for k in s["k"]
                        if is_listener(k) and k.get("l") == "wild"),
                    key=lambda t: (t[0], num(t[1]) or 0))
        bad = [t for t in wl if t[1] not in expect_wild]
        G["wildcard"] = ("WARN" if bad else "OK", "wild=%d expected=%d unexpected=%d ports=%s"
                         % (len(wl), len(wl) - len(bad), len(bad), ",".join("%s:%s" % t for t in bad) or "-"))
    # sockstat
    u = need("ss", "stat", "snmp")
    if u:
        G["sockstat"] = ("UNKNOWN", u)
    else:
        diffs = [(f["i"],) + d for f in F for d in f["differ"]]
        G["sockstat"] = ("WARN" if diffs else "OK", "compared=%d differ=%d first=%s"
                         % (len(PAIRS) * n, len(diffs), "%s:%s:%s:%s" % diffs[0] if diffs else "-"))
    # nodefds
    u = need("ss", "extra", "scan")
    if u:
        G["nodefds"] = ("UNKNOWN", u)
    else:
        gaps = [f["nodefds"] - f["nodeheld"] for f in F]
        G["nodefds"] = ("WARN" if any(gaps) else "OK", "differ_samples=%d min_gap=%d max_gap=%d"
                        % (sum(1 for g in gaps if g), min(gaps), max(gaps)))
    # unlisted
    u = need("ss", "extra", "stat")
    if u:
        G["unlisted"] = ("UNKNOWN", u)
    else:
        un = [f["unlisted"] for f in F]
        G["unlisted"] = ("WARN" if any(un) else "OK", "nonzero_samples=%d min=%d max=%d"
                         % (sum(1 for v in un if v), min(un), max(un)))
    # coverage
    u = need("ss", "snmp")
    churn = None
    if u is None and (n < 2 or n != len(D["samples"])):
        u = "needs_two_samples_without_a_gap=1"
    if u is None:
        a, z = F[0]["snmp"], F[-1]["snmp"]
        d = {key: z[key] - a[key] for key in a}
        if min(d.values()) < 0:
            u = "counter_went_back=1"
        else:
            opened = d["active"] + d["passive"]
            seen_new = sum(f["new"] for f in F)
            churn = (opened, d, seen_new, sum(f["closed"] for f in F), opened - d["fails"] - seen_new)
    if churn is not None:
        opened, d, seen_new, seen_closed, unseen = churn
        line("churn", (("opened", opened), ("active", d["active"]), ("passive", d["passive"]),
                       ("failed", d["fails"]), ("resets", d["resets"]), ("seen_new", seen_new),
                       ("seen_closed", seen_closed), ("unseen", unseen), ("tw_max", max(f["tw"] for f in F))))
        G["coverage"] = ("OK" if unseen == 0 else "WARN", "opened=%d failed=%d seen_new=%d unseen=%d"
                         % (opened, d["fails"], seen_new, unseen))
    else:
        G["coverage"] = ("UNKNOWN", u)
    for c in CHECKS:
        out.append("check %s grade=%s %s" % (c, G[c][0], G[c][1]))
    grades = [G[c][0] for c in CHECKS]
    verdict = "UNKNOWN" if "UNKNOWN" in grades else "WARN" if "WARN" in grades else "OK"
    out.append("verdict grade=%s ok=%d warn=%d unknown=%d"
               % (verdict, grades.count("OK"), grades.count("WARN"), grades.count("UNKNOWN")))
    return out, verdict


def main(argv):
    args = argv[1:]
    expect_wild, outside_comm, paths = (), ("dockerd",), []
    while args:
        a = args.pop(0)
        if a == "--expect-wild" and args:
            expect_wild = tuple(x for x in args.pop(0).split(",") if x)
        elif a == "--outside-comm" and args:
            outside_comm = tuple(x for x in args.pop(0).split(",") if x)
        elif a.startswith("--"):
            paths = []
            break
        else:
            paths.append(a)
    if len(paths) != 1:
        sys.stderr.write("use: sockcensus.py collect.txt [--expect-wild PORTS] [--outside-comm NAMES]\n")
        return 3
    try:
        with open(paths[0], "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError as e:
        sys.stderr.write("cannot read %s: %s\n" % (paths[0], e.strerror))
        return 3
    out, verdict = analyze(text, expect_wild, outside_comm)
    sys.stdout.write("\n".join(out) + "\n")
    return {"OK": 0, "WARN": 1, "UNKNOWN": 2}[verdict]


if __name__ == "__main__":
    sys.exit(main(sys.argv))
