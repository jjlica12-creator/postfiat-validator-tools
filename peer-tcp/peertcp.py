#!/usr/bin/env python3
"""peertcp.py: per-connection TCP health of a postfiatd node, from the output of
host-collect.sh (labels only, no addresses). Python standard library only.

Use:  python3 peertcp.py collect.txt [--listen 2559] [--other-ports 5005,6005,6006,50051]
Exit: 0 OK, 1 WARN, 2 FAIL, 3 UNKNOWN, 4 the file cannot be read as a collection.
"""
import sys

# Limits. Only RTT_HIGH_MS comes from the node's source (peerHighLatency); the
# others are this tool's own and are explained in NOTE.md.
RETRANS_TOTAL = (0.5, 2.0)      # % of bytes sent that were retransmissions, all peers
RETRANS_CONN = (1.0, 5.0)       # the same for the worst single connection
MIN_BYTES = 100000              # a connection must send this much to be graded alone
SILENCE_MS = (15000, 60000)     # longest time since data last arrived from a peer
LIMITED_PCT = (1.0, 10.0)       # % of the time sending was held by the peer's window / our buffer
CHURN = (1, 4)                  # peer connections that closed in the window
RTT_HIGH_MS = 300.0             # median smoothed RTT at or above this is "high latency"
COVERAGE_PCT = 90.0             # share of the namespace's segments the sampled connections explain
COUNTERS = ("bytes_sent", "bytes_acked", "bytes_received", "bytes_retrans", "segs_out",
            "segs_in", "data_segs_out", "retrans_total", "busy_ms", "rwnd_ms", "sndbuf_ms")
ORDER = {"OK": 0, "WARN": 1, "FAIL": 2, "UNKNOWN": 3}


def ms(text):
    """'299702920ms' or '16ms(0.0%)' -> whole milliseconds"""
    return int(text.split("ms")[0])


def parse_socket(words):
    """words after 's': local, peer, recvq=, sendq=, then the ss tokens"""
    local, peer = words[0], words[1]
    c = {"local": local.rsplit(":", 1)[0], "lport": local.rsplit(":", 1)[1],
         "peer": peer.rsplit(":", 1)[0], "pport": peer.rsplit(":", 1)[1],
         "recvq": int(words[2].split("=")[1]), "sendq": int(words[3].split("=")[1]),
         "rtt": None, "minrtt": None, "lastrcv": 0}
    for k in COUNTERS:
        c[k] = 0                 # ss leaves out a field whose value is zero
    for w in words[4:]:
        if ":" not in w:
            continue             # cubic, app_limited, "send", "<n>bps", ...
        k, v = w.split(":", 1)
        if k in ("bytes_sent", "bytes_acked", "bytes_received", "bytes_retrans",
                 "segs_out", "segs_in", "data_segs_out", "lastrcv"):
            c[k] = int(v)
        elif k == "retrans":
            c["retrans_total"] = int(v.split("/")[1])
        elif k == "rtt":
            c["rtt"] = float(v.split("/")[0])
        elif k == "minrtt":
            c["minrtt"] = float(v)
        elif k == "busy":
            c["busy_ms"] = ms(v)
        elif k == "rwnd_limited":
            c["rwnd_ms"] = ms(v)
        elif k == "sndbuf_limited":
            c["sndbuf_ms"] = ms(v)
    return c


def kv(words):
    return {w.split("=", 1)[0]: w.split("=", 1)[1] for w in words if "=" in w}


def parse(text):
    r = {"begin": None, "before": None, "after": None, "end": False, "samples": [], "bad": 0}
    cur = None
    for line in text.splitlines():
        w = line.split()
        if not w:
            continue
        if w[0] == "@begin":
            r["begin"] = kv(w[1:])
        elif w[0] == "@container" and len(w) > 1:
            r[w[1]] = " ".join(w[2:])
        elif w[0] == "@end":
            r["end"] = True
        elif w[0] == "@sample":
            cur = {"i": int(w[1]), "t": int(kv(w[2:])["t_ns"]), "socks": {}, "ssrc": None,
                   "sn": None, "snmp": None, "dev": {}, "led": None}
            r["samples"].append(cur)
        elif cur is None:
            continue
        elif w[0] == "s":
            try:
                c = parse_socket(w[1:])
            except (ValueError, IndexError):
                r["bad"] += 1
                continue
            key = (c["peer"], c["pport"], c["lport"])
            cur["socks"][key] = c
        elif w[0] == "bad":
            r["bad"] += 1
        elif w[0] == "ssrc" and len(w) > 1:
            cur["ssrc"] = w[1]
        elif w[0] == "sn" and len(w) > 1:
            cur["sn"] = int(w[1])
        elif w[0] == "snmp" and len(w) > 2:
            cur["snmp"] = {k: int(v) for k, v in kv(w[1:]).items()}
        elif w[0] == "dev" and len(w) > 2:
            cur["dev"][w[1]] = {k: int(v) for k, v in kv(w[2:]).items()}
        elif w[0] == "led" and len(w) > 1 and w[1].isdigit():
            cur["led"] = int(w[1])
    return r


def direction(key, c, listen, others):
    if c["peer"].startswith("self") or key[2] in others:
        return "other"           # loopback or one of the node's other listening ports
    return "in" if key[2] == listen else "out"


def pct(a, b):
    return None if b <= 0 else 100.0 * a / b


def median(v):
    v = sorted(v)
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2.0


def grade(value, limits):
    if value is None:
        return "OK"
    return "OK" if value < limits[0] else "WARN" if value < limits[1] else "FAIL"


def f(x, d=3):
    return "n/a" if x is None else "%.*f" % (d, x)


def analyze(text, listen="2559", others=("5005", "6005", "6006", "50051")):
    r = parse(text)
    S = r["samples"]
    if r["begin"] is None or len(S) < 1:
        return None
    out, checks = [], []
    expected = int(r["begin"].get("n", "0"))
    complete = (r["end"] and len(S) == expected and len(S) >= 2 and r["bad"] == 0
                and all(s["ssrc"] == "0" and s["sn"] == len(s["socks"]) for s in S))
    same = r["before"] is not None and r["before"] == r["after"]
    elapsed = (S[-1]["t"] - S[0]["t"]) / 1e9
    leds = [s["led"] for s in S]
    led_ok = all(x is not None for x in leds) and all(b >= a for a, b in zip(leds, leds[1:]))
    ledgers = leds[-1] - leds[0] if led_ok else None
    out.append("window samples=%d expected=%d elapsed_s=%s ledgers=%s complete=%s container_same=%s"
               % (len(S), expected, f(elapsed), "n/a" if ledgers is None else ledgers,
                  "yes" if complete else "no", "yes" if same else "no"))
    # connections
    keys = []
    for s in S:
        for k in s["socks"]:
            if k not in keys:
                keys.append(k)
    conns = []
    for k in keys:
        seen = [n for n, s in enumerate(S) if k in s["socks"]]
        first, last = S[seen[0]]["socks"][k], S[seen[-1]]["socks"][k]
        c = {"key": k, "id": "%s:%s/%s" % k, "dir": direction(k, first, listen, others),
             "seen": len(seen), "span": (S[seen[-1]]["t"] - S[seen[0]]["t"]) / 1e9}
        gap = seen[-1] - seen[0] + 1 != len(seen)
        if gap:
            c["status"] = "gap"
        elif seen[0] == 0 and seen[-1] == len(S) - 1:
            c["status"] = "stable"
        elif seen[0] > 0 and seen[-1] < len(S) - 1:
            c["status"] = "brief"
        else:
            c["status"] = "opened" if seen[0] > 0 else "closed"
        rows = [S[n]["socks"][k] for n in seen]
        c["reset"] = any(b[x] < a[x] for a, b in zip(rows, rows[1:]) for x in COUNTERS)
        for x in COUNTERS:
            c[x] = last[x] - first[x]
        rtts = [x["rtt"] for x in rows if x["rtt"] is not None]
        c["rtt_min"] = min(rtts) if rtts else None
        c["rtt_med"] = median(rtts) if rtts else None
        c["rtt_max"] = max(rtts) if rtts else None
        mins = [x["minrtt"] for x in rows if x["minrtt"] is not None]
        c["minrtt"] = min(mins) if mins else None
        c["lastrcv_max"] = max(x["lastrcv"] for x in rows)
        c["recvq_n"] = sum(1 for x in rows if x["recvq"] > 0)
        c["sendq_n"] = sum(1 for x in rows if x["sendq"] > 0)
        c["usable"] = len(seen) >= 2 and not c["reset"] and not gap
        c["retrans_pct"] = pct(c["bytes_retrans"], c["bytes_sent"]) if c["usable"] else None
        span_ms = c["span"] * 1000.0
        c["rwnd_pct"] = pct(c["rwnd_ms"], span_ms) if c["usable"] else None
        c["sndbuf_pct"] = pct(c["sndbuf_ms"], span_ms) if c["usable"] else None
        c["busy_pct"] = pct(c["busy_ms"], span_ms) if c["usable"] else None
        conns.append(c)
    peers = [c for c in conns if c["dir"] != "other"]
    use = [c for c in peers if c["usable"]]
    tx = sum(c["bytes_sent"] for c in use)
    rx = sum(c["bytes_received"] for c in use)
    rt = sum(c["bytes_retrans"] for c in use)
    count = lambda st: sum(1 for c in peers if c["status"] == st)
    out.append("conns all=%d peer=%d other=%d stable=%d opened=%d closed=%d brief=%d gap=%d reset=%d "
               "inbound=%d outbound=%d peers=%d"
               % (len(conns), len(peers), len(conns) - len(peers), count("stable"), count("opened"),
                  count("closed"), count("brief"), count("gap"), sum(1 for c in peers if c["reset"]),
                  sum(1 for c in peers if c["dir"] == "in"), sum(1 for c in peers if c["dir"] == "out"),
                  len(set(c["key"][0] for c in peers))))
    per = lambda v: None if not ledgers else v / ledgers
    out.append("total tx_bytes=%d rx_bytes=%d retrans_bytes=%d retrans_pct=%s tx_per_ledger=%s "
               "rx_per_ledger=%s tx_bps=%s rx_bps=%s"
               % (tx, rx, rt, f(pct(rt, tx)), f(per(tx), 1), f(per(rx), 1),
                  f(tx * 8 / elapsed if elapsed > 0 else None, 0),
                  f(rx * 8 / elapsed if elapsed > 0 else None, 0)))
    for d in ("in", "out"):
        g = [c for c in use if c["dir"] == d]
        gt, gr = sum(c["bytes_sent"] for c in g), sum(c["bytes_received"] for c in g)
        out.append("direction dir=%s conns=%d tx_bytes=%d rx_bytes=%d tx_share=%s rx_share=%s"
                   % (d, len(g), gt, gr, f(pct(gt, tx), 2), f(pct(gr, rx), 2)))
    ranked = sorted(use, key=lambda c: (-(c["bytes_sent"] + c["bytes_received"]), c["id"]))
    half, acc = 0, 0
    for c in ranked:
        if 2 * acc >= tx + rx:
            break
        acc += c["bytes_sent"] + c["bytes_received"]
        half += 1
    top = ranked[0] if ranked else None
    out.append("concentration top=%s top_share=%s conns_for_half=%d"
               % (top["id"] if top else "n/a",
                  f(pct(top["bytes_sent"] + top["bytes_received"], tx + rx), 2) if top else "n/a", half))
    for c in sorted(conns, key=lambda c: (c["dir"] == "other", -(c["bytes_sent"] + c["bytes_received"])
                                          if c["usable"] else 1, c["id"])):
        u = c["usable"]
        out.append("conn id=%s dir=%s status=%s seen=%d reset=%s tx_bytes=%s rx_bytes=%s acked_bytes=%s "
                   "retrans_bytes=%s retrans_segs=%s retrans_pct=%s tx_share=%s rx_share=%s "
                   "tx_per_ledger=%s rx_per_ledger=%s rtt_min=%s rtt_med=%s rtt_max=%s minrtt=%s "
                   "lastrcv_max_ms=%d busy_pct=%s rwnd_pct=%s sndbuf_pct=%s recvq_samples=%d sendq_samples=%d"
                   % (c["id"], c["dir"], c["status"], c["seen"], "yes" if c["reset"] else "no",
                      c["bytes_sent"] if u else "n/a", c["bytes_received"] if u else "n/a",
                      c["bytes_acked"] if u else "n/a", c["bytes_retrans"] if u else "n/a",
                      c["retrans_total"] if u else "n/a", f(c["retrans_pct"]),
                      f(pct(c["bytes_sent"], tx), 2) if u and c["dir"] != "other" else "n/a",
                      f(pct(c["bytes_received"], rx), 2) if u and c["dir"] != "other" else "n/a",
                      f(per(c["bytes_sent"]), 1) if u and c["status"] == "stable" else "n/a",
                      f(per(c["bytes_received"]), 1) if u and c["status"] == "stable" else "n/a",
                      f(c["rtt_min"]), f(c["rtt_med"]), f(c["rtt_max"]), f(c["minrtt"]),
                      c["lastrcv_max"], f(c["busy_pct"], 2), f(c["rwnd_pct"], 2), f(c["sndbuf_pct"], 2),
                      c["recvq_n"], c["sendq_n"]))
    # namespace counters against the sum over sampled connections
    a, b = S[0]["snmp"], S[-1]["snmp"]
    allu = [c for c in conns if c["usable"]]
    seg_sum = sum(c["segs_out"] for c in allu)
    ret_sum = sum(c["retrans_total"] for c in allu)
    cover = None
    if a and b and all(b.get(k, -1) >= a.get(k, 0) for k in ("OutSegs", "RetransSegs", "InSegs")):
        d = {k: b[k] - a[k] for k in b if k in a}
        cover = pct(seg_sum, d["OutSegs"])
        out.append("namespace out_segs=%d retrans_segs=%d in_segs=%d active_opens=%d passive_opens=%d "
                   "attempt_fails=%d estab_resets=%d conn_segs_out=%d conn_retrans_segs=%d coverage_pct=%s "
                   "ns_retrans_pct=%s"
                   % (d["OutSegs"], d["RetransSegs"], d["InSegs"], d.get("ActiveOpens", 0),
                      d.get("PassiveOpens", 0), d.get("AttemptFails", 0), d.get("EstabResets", 0),
                      seg_sum, ret_sum, f(cover, 2), f(pct(d["RetransSegs"], d["OutSegs"]))))
    else:
        out.append("namespace missing")
    for name in sorted(S[0]["dev"]):
        x, y = S[0]["dev"][name], S[-1]["dev"].get(name)
        if y:
            out.append("interface name=%s tx_bytes=%d rx_bytes=%d tx_packets=%d rx_packets=%d"
                       % (name, y["tx_bytes"] - x["tx_bytes"], y["rx_bytes"] - x["rx_bytes"],
                          y["tx_packets"] - x["tx_packets"], y["rx_packets"] - x["rx_packets"]))
    # checks
    def check(name, g, value, why):
        checks.append(g)
        out.append("check %s grade=%s value=%s %s" % (name, g, value, why))

    check("input", "OK" if complete else "UNKNOWN", "%d/%d" % (len(S), expected),
          "limit=all samples, every socket listing succeeded, no unreadable line, @end present")
    check("container", "OK" if same else "UNKNOWN", "same" if same else "changed-or-missing",
          "limit=StartedAt and RestartCount equal before and after")
    check("ledgers", "OK" if ledgers else "UNKNOWN", "n/a" if ledgers is None else ledgers,
          "limit=ledger number present in every sample and moved forward")
    nres = sum(1 for c in peers if c["reset"] or c["status"] == "gap")
    check("counter_resets", "OK" if nres == 0 else "UNKNOWN", nres,
          "limit=0 peer connections whose counter went down or that vanished and came back")
    v = pct(rt, tx)
    check("retrans_total", "UNKNOWN" if not use else grade(v, RETRANS_TOTAL), f(v),
          "limit=warn %s fail %s (%% of bytes sent)" % RETRANS_TOTAL)
    big = [c for c in use if c["bytes_sent"] >= MIN_BYTES]
    worst = max(big, key=lambda c: (c["retrans_pct"], c["id"])) if big else None
    check("retrans_worst", grade(worst["retrans_pct"], RETRANS_CONN) if worst else "OK",
          f(worst["retrans_pct"]) if worst else "n/a",
          "conn=%s limit=warn %s fail %s, connections that sent at least %d bytes"
          % ((worst["id"] if worst else "none",) + RETRANS_CONN + (MIN_BYTES,)))
    sil = max(peers, key=lambda c: (c["lastrcv_max"], c["id"])) if peers else None
    check("silence", grade(sil["lastrcv_max"], SILENCE_MS) if sil else "UNKNOWN",
          sil["lastrcv_max"] if sil else "n/a",
          "conn=%s limit=warn %d fail %d ms since data last arrived"
          % ((sil["id"] if sil else "none",) + SILENCE_MS))
    for name, key in (("peer_window", "rwnd_pct"), ("send_buffer", "sndbuf_pct")):
        w = max(use, key=lambda c: (c[key], c["id"])) if use else None
        check(name, grade(w[key], LIMITED_PCT) if w else "OK", f(w[key], 2) if w else "n/a",
              "conn=%s limit=warn %s fail %s (%% of the time)" % ((w["id"] if w else "none",) + LIMITED_PCT))
    stuck = sum(1 for c in peers if c["seen"] >= 3 and c["recvq_n"] == c["seen"])
    check("unread_data", "OK" if stuck == 0 else "WARN", stuck,
          "limit=0 peer connections with unread received data in every sample (3 or more samples)")
    closed = count("closed") + count("brief")
    check("churn", "OK" if closed <= CHURN[0] else "WARN" if closed <= CHURN[1] else "FAIL", closed,
          "limit=warn above %d fail above %d peer connections closed in the window" % CHURN)
    high = sum(1 for c in peers if c["rtt_med"] is not None and c["rtt_med"] >= RTT_HIGH_MS)
    check("high_latency", "OK" if high == 0 else "WARN", high,
          "limit=0 peer connections with median RTT at or above %.0f ms" % RTT_HIGH_MS)
    check("coverage", "UNKNOWN" if cover is None else "OK" if cover >= COVERAGE_PCT else "WARN",
          f(cover, 2), "limit=warn below %.0f %% of the namespace's sent segments explained" % COVERAGE_PCT)
    overall = max(checks, key=lambda g: ORDER[g])
    out.append("verdict %s ok=%d warn=%d fail=%d unknown=%d"
               % (overall, checks.count("OK"), checks.count("WARN"), checks.count("FAIL"),
                  checks.count("UNKNOWN")))
    return overall, out


def main(argv):
    args, opt, rest = [], {}, argv[1:]
    while rest:
        if rest[0].startswith("--") and len(rest) > 1:
            opt[rest[0]] = rest[1]
            rest = rest[2:]
        else:
            args.append(rest[0])
            rest = rest[1:]
    if len(args) < 1:
        sys.stderr.write(__doc__)
        return 4
    try:
        text = open(args[0]).read()
    except OSError as e:
        sys.stderr.write("cannot read %s: %s\n" % (args[0], e))
        return 4
    res = analyze(text, opt.get("--listen", "2559"),
                  tuple(opt.get("--other-ports", "5005,6005,6006,50051").split(",")))
    if res is None:
        sys.stderr.write("not a collection: no @begin line or no sample\n")
        return 4
    print("\n".join(res[1]))
    return ORDER[res[0]]


if __name__ == "__main__":
    sys.exit(main(sys.argv))
