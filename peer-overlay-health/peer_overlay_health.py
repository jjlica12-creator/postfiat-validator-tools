#!/usr/bin/env python3
"""peer_overlay_health.py - read-only peer / overlay health checker for Post Fiat validators.

What it does (all read-only):
  * samples the node's admin `peers` and `server_info` RPC N times, INTERVAL seconds apart
  * fetches the public VHS topology (/v1/network/topology: nodes + links) at the start and at the end
  * computes: peer count, inbound/outbound split, version spread, latency percentiles,
    peer uptime distribution, churn (joins/leaves between samples + server_info
    peer_disconnects counters), concentration proxies (same /24, same server_domain,
    same VHS country), and how many local peers VHS also knows
  * applies numeric WARN/CRIT thresholds (override with --thresholds JSON)
  * labels a metric INSUFFICIENT_DATA when the data or window cannot support it

Privacy: peer IPs and node public keys never leave the script in clear text. They are
replaced by keyed hashes (HMAC-SHA256 with a random per-run salt written only to
<out>/salt.key, mode 600 - keep it private; it lets the operator re-link ids later).
VHS geo fields below country (city, region, postal code, lat/long, timezone) are dropped.
The node's own validator key (`pubkey_validator`) is never stored.

It never restarts anything, never writes config and does not read config files.

Usage (as a user that may run `docker exec`):
  python3 peer_overlay_health.py --samples 30 --interval 60 --out ./run
  python3 peer_overlay_health.py --rpc-url http://127.0.0.1:5005 ...   # node without Docker (admin port)
  python3 peer_overlay_health.py --self-test                          # offline checks of the metric code
Flags / env:
  --container NAME   (env POH_CONTAINER, default postfiatd)  docker exec target
  --rpc-url URL      (env POH_RPC_URL) call the admin RPC directly instead of via docker exec
  --vhs URL          (env POH_VHS, default https://vhs.testnet.postfiat.org); --vhs '' disables VHS
  --thresholds FILE  JSON with any of the keys in DEFAULT_THRESHOLDS
Exit code: 0 OK, 1 WARN, 2 CRIT, 3 tool error.
"""
import argparse, hashlib, hmac, ipaddress, json, os, secrets, statistics, subprocess, sys, time
import urllib.request
from datetime import datetime, timezone

VERSION = "1.0.0"

DEFAULT_THRESHOLDS = {
    "peer_count_warn": 10, "peer_count_crit": 5,          # fewer peers than this
    "outbound_warn": 3, "outbound_crit": 1,               # fewer outbound peers than this
    "inbound_warn": 1,                                     # 0 inbound = peer port likely unreachable
    "latency_p90_warn_ms": 800, "latency_p90_crit_ms": 1500,
    "other_version_warn_pct": 25,                          # % of peers not on our build
    "churn_leaves_per_h_warn": 6, "churn_leaves_per_h_crit": 21,
    "same_prefix_warn_pct": 30,                            # % of peers in one /24 (or /48)
    "same_domain_warn_pct": 30,                            # % of peers declaring one server_domain
    "min_window_s_for_churn": 1800, "min_samples_for_churn": 10,
}

PEER_KEEP = ("inbound", "latency", "uptime", "version", "protocol", "network_id",
             "complete_ledgers", "ledger", "load", "metrics", "server_domain", "cluster", "status")
VHS_KEEP = ("networks", "complete_ledgers", "port", "uptime", "version", "server_state",
            "io_latency_ms", "load_factor_server", "inbound_count", "outbound_count", "country_code")


def utcnow():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Hasher:
    def __init__(self, salt):
        self.salt = salt

    def h(self, prefix, value):
        if value in (None, ""):
            return None
        return prefix + hmac.new(self.salt, str(value).encode(), hashlib.sha256).hexdigest()[:10]

    def ip_parts(self, addr):
        """'1.2.3.4:51235' / '[::ffff:1.2.3.4]:51235' -> (ip_hash, prefix_hash, family)."""
        if not addr:
            return None, None, None
        host = addr
        if host.startswith("["):
            host = host[1:host.index("]")]
        elif host.count(":") == 1:
            host = host.split(":")[0]
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            return self.h("ip-", host), None, "unknown"
        if ip.version == 6 and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        net = ipaddress.ip_network(f"{ip}/{24 if ip.version == 4 else 48}", strict=False)
        return self.h("ip-", str(ip)), self.h("net-", str(net)), f"ipv{ip.version}"


def rpc(args, method, params=None):
    body = json.dumps({"method": method, "params": [params or {}]})
    if args.rpc_url:
        req = urllib.request.Request(args.rpc_url, data=body.encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=args.timeout) as r:
            out = r.read()
    else:
        out = subprocess.run(["docker", "exec", args.container, "curl", "-s", "-m", str(args.timeout),
                              "localhost:5005", "-d", body], capture_output=True, timeout=args.timeout + 10,
                             check=True).stdout
    res = json.loads(out)["result"]
    if res.get("status") != "success":
        raise RuntimeError(f"{method}: {res.get('error') or res.get('status')}")
    return res


def http_json(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": "peer_overlay_health/" + VERSION})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def redact_peer(p, H):
    ip_h, net_h, fam = H.ip_parts(p.get("address"))
    row = {"id": H.h("p-", p.get("public_key")), "ip_h": ip_h, "net_h": net_h, "family": fam}
    for k in PEER_KEEP:
        if k in p:
            row[k] = p[k]
    return row


def redact_vhs(nodes, H):
    out = []
    for n in nodes:
        ip_h, net_h, fam = H.ip_parts(n.get("ip"))
        row = {"id": H.h("p-", n.get("node_public_key")), "ip_h": ip_h, "net_h": net_h}
        for k in VHS_KEEP:
            if k in n:
                row[k] = n[k]
        out.append(row)
    return out


def take_sample(args, H, self_id):
    t0 = time.time()
    si = rpc(args, "server_info")["info"]
    peers = rpc(args, "peers").get("peers") or []
    info = {k: si.get(k) for k in ("server_state", "peers", "network_id", "build_version", "uptime",
                                     "peer_disconnects", "peer_disconnects_resources", "io_latency_ms")}
    info["validated_seq"] = (si.get("validated_ledger") or {}).get("seq")
    if self_id is None:
        self_id = H.h("p-", si.get("pubkey_node"))
    return {"t": utcnow(), "epoch": round(t0, 1), "server_info": info,
            "peers": [redact_peer(p, H) for p in peers]}, self_id


def pct(values, q):
    if not values:
        return None
    s = sorted(values)
    k = max(0, min(len(s) - 1, int(round(q / 100.0 * (len(s) - 1)))))
    return s[k]


def level(value, warn, crit, below=True):
    if value is None:
        return "INSUFFICIENT_DATA"
    if below:
        return "CRIT" if crit is not None and value < crit else "WARN" if value < warn else "OK"
    return "CRIT" if crit is not None and value > crit else "WARN" if value > warn else "OK"


def analyse(samples, vhs_start, vhs_end, self_id, th):
    """Pure function: raw samples -> metrics + checks. Used by the run and by --self-test."""
    m, checks = {}, []
    counts = [len(s["peers"]) for s in samples]
    last = samples[-1]["peers"] if samples else []
    m["samples"] = len(samples)
    m["window_s"] = round(samples[-1]["epoch"] - samples[0]["epoch"], 1) if len(samples) > 1 else 0
    m["peer_count"] = {"min": min(counts) if counts else None, "median": statistics.median(counts) if counts else None,
                       "max": max(counts) if counts else None, "last": len(last)}
    inb = [sum(1 for p in s["peers"] if p.get("inbound")) for s in samples]
    outb = [c - i for c, i in zip(counts, inb)]
    m["inbound"] = {"min": min(inb) if inb else None, "last": inb[-1] if inb else None}
    m["outbound"] = {"min": min(outb) if outb else None, "last": outb[-1] if outb else None}
    vers = {}
    for p in last:
        vers[p.get("version", "?")] = vers.get(p.get("version", "?"), 0) + 1
    own = samples[-1]["server_info"].get("build_version") if samples else None
    m["versions_last"] = dict(sorted(vers.items(), key=lambda kv: -kv[1]))
    m["own_version"] = own
    other = sum(v for k, v in vers.items() if own and k != own)
    m["other_version_pct"] = round(100.0 * other / len(last), 1) if last else None
    lat_all = [p["latency"] for s in samples for p in s["peers"] if isinstance(p.get("latency"), (int, float))]
    m["latency_ms"] = {"p50": pct(lat_all, 50), "p90": pct(lat_all, 90), "max": max(lat_all) if lat_all else None,
                       "n": len(lat_all)}
    up = [p.get("uptime") for p in last if isinstance(p.get("uptime"), (int, float))]
    m["peer_uptime_last_s"] = {"min": min(up) if up else None, "median": statistics.median(up) if up else None,
                               "max": max(up) if up else None,
                               "under_10min": sum(1 for u in up if u < 600), "under_1h": sum(1 for u in up if u < 3600),
                               "over_24h": sum(1 for u in up if u >= 86400)}
    # churn between consecutive samples (by hashed node key)
    joins = leaves = 0
    events = []
    for a, b in zip(samples, samples[1:]):
        sa, sb = {p["id"] for p in a["peers"]}, {p["id"] for p in b["peers"]}
        j, l = sorted(sb - sa), sorted(sa - sb)
        joins += len(j)
        leaves += len(l)
        if j or l:
            events.append({"t": b["t"], "joined": j, "left": l})
    m["churn"] = {"joins": joins, "leaves": leaves, "events": events}
    pd = [s["server_info"].get("peer_disconnects") for s in samples]
    pdr = [s["server_info"].get("peer_disconnects_resources") for s in samples]
    try:
        m["churn"]["peer_disconnects_delta"] = int(pd[-1]) - int(pd[0])
        m["churn"]["peer_disconnects_resources_delta"] = int(pdr[-1]) - int(pdr[0])
        m["churn"]["peer_disconnects_total_since_start"] = int(pd[-1])
    except (TypeError, ValueError, IndexError):
        m["churn"]["peer_disconnects_delta"] = None
    enough = m["window_s"] >= th["min_window_s_for_churn"] and len(samples) >= th["min_samples_for_churn"]
    if enough:
        m["churn"]["leaves_per_h"] = round(leaves * 3600.0 / m["window_s"], 2)
        m["churn"]["joins_per_h"] = round(joins * 3600.0 / m["window_s"], 2)
    else:
        m["churn"]["leaves_per_h"] = None
        m["churn"]["insufficient_reason"] = (f"window {m['window_s']} s / {len(samples)} samples < required "
                                             f"{th['min_window_s_for_churn']} s / {th['min_samples_for_churn']}")
    # concentration proxies (last sample). No operator field exists, so these are proxies only.
    def top_share(key):
        c = {}
        for p in last:
            v = p.get(key)
            if v:
                c[v] = c.get(v, 0) + 1
        if not c:
            return None, 0
        k, v = max(c.items(), key=lambda kv: kv[1])
        return k, v
    k, v = top_share("net_h")
    m["concentration"] = {"top_prefix": k, "top_prefix_peers": v,
                          "top_prefix_pct": round(100.0 * v / len(last), 1) if last else None,
                          "distinct_prefixes": len({p.get("net_h") for p in last if p.get("net_h")})}
    k, v = top_share("server_domain")
    with_dom = sum(1 for p in last if p.get("server_domain"))
    m["concentration"].update({"top_domain": k, "top_domain_peers": v, "peers_with_domain": with_dom,
                               "top_domain_pct": round(100.0 * v / len(last), 1) if last and with_dom else None})
    # VHS comparison
    if vhs_start is not None or vhs_end is not None:
        vhs = vhs_end if vhs_end is not None else vhs_start
        by_id = {n["id"]: n for n in vhs if n.get("id")}
        by_ip = {n["ip_h"]: n for n in vhs if n.get("ip_h")}
        matched, countries = 0, {}
        for p in last:
            n = by_id.get(p["id"]) or by_ip.get(p.get("ip_h"))
            if n:
                matched += 1
                cc = n.get("country_code") or "?"
                countries[cc] = countries.get(cc, 0) + 1
        me = by_id.get(self_id)
        m["vhs"] = {"nodes": len(vhs), "local_peers_known_to_vhs": matched,
                    "local_peers_known_pct": round(100.0 * matched / len(last), 1) if last else None,
                    "matched_peer_countries": dict(sorted(countries.items(), key=lambda kv: -kv[1])),
                    "vhs_versions": {}, "self_in_vhs": bool(me),
                    "self_vhs_view": {k: me.get(k) for k in ("inbound_count", "outbound_count", "version",
                                                            "server_state", "uptime")} if me else None,
                    "vhs_links_reported": None}
        for n in vhs:
            m["vhs"]["vhs_versions"][n.get("version", "?")] = m["vhs"]["vhs_versions"].get(n.get("version", "?"), 0) + 1
        if vhs_start is not None and vhs_end is not None:
            a, b = {n["id"] for n in vhs_start}, {n["id"] for n in vhs_end}
            m["vhs"]["nodes_appeared"], m["vhs"]["nodes_disappeared"] = len(b - a), len(a - b)
        top_cc = max(countries.values()) if countries else 0
        m["vhs"]["top_country_pct_of_matched"] = round(100.0 * top_cc / matched, 1) if matched else None
    else:
        m["vhs"] = None

    def add(name, value, lvl, note=""):
        checks.append({"check": name, "value": value, "level": lvl, "note": note})
    add("peer_count_min", m["peer_count"]["min"], level(m["peer_count"]["min"], th["peer_count_warn"], th["peer_count_crit"]),
        f"WARN <{th['peer_count_warn']}, CRIT <{th['peer_count_crit']}")
    add("outbound_min", m["outbound"]["min"], level(m["outbound"]["min"], th["outbound_warn"], th["outbound_crit"]),
        f"WARN <{th['outbound_warn']}, CRIT <{th['outbound_crit']}")
    add("inbound_min", m["inbound"]["min"], level(m["inbound"]["min"], th["inbound_warn"], None),
        "WARN when 0 inbound: peer port probably unreachable from outside")
    add("latency_p90_ms", m["latency_ms"]["p90"],
        level(m["latency_ms"]["p90"], th["latency_p90_warn_ms"], th["latency_p90_crit_ms"], below=False),
        f"WARN >{th['latency_p90_warn_ms']}, CRIT >{th['latency_p90_crit_ms']}")
    add("other_version_pct", m["other_version_pct"],
        level(m["other_version_pct"], th["other_version_warn_pct"], None, below=False),
        f"WARN >{th['other_version_warn_pct']}% of peers on a different build")
    lph = m["churn"]["leaves_per_h"]
    add("peer_leaves_per_h", lph,
        level(lph, th["churn_leaves_per_h_warn"], th["churn_leaves_per_h_crit"], below=False),
        m["churn"].get("insufficient_reason", f"WARN >{th['churn_leaves_per_h_warn']}/h, CRIT >{th['churn_leaves_per_h_crit']}/h"))
    add("same_prefix_pct", m["concentration"]["top_prefix_pct"],
        level(m["concentration"]["top_prefix_pct"], th["same_prefix_warn_pct"], None, below=False),
        f"proxy for one operator/provider; WARN >{th['same_prefix_warn_pct']}%")
    dpct = m["concentration"]["top_domain_pct"]
    add("same_domain_pct", dpct, level(dpct, th["same_domain_warn_pct"], None, below=False),
        f"only {with_dom} of {len(last)} peers declare server_domain" if last else "no peers")
    if m["vhs"] is None:
        add("vhs_known_pct", None, "INSUFFICIENT_DATA", "VHS disabled or unreachable")
    else:
        add("vhs_known_pct", m["vhs"]["local_peers_known_pct"], "INFO",
            "share of local peers VHS also lists; VHS crawls only public nodes, so <100% is normal")
        add("vhs_peer_links", None, "INSUFFICIENT_DATA",
            f"VHS topology returned link_count={m['vhs'].get('vhs_links_reported')}: no edge data, so local peer set cannot be checked against VHS edges")
    add("operator_concentration", None, "INSUFFICIENT_DATA",
        "neither peers RPC nor VHS topology names operators; /24 and server_domain are proxies only")
    order = {"CRIT": 3, "WARN": 2, "OK": 1, "INFO": 0, "INSUFFICIENT_DATA": 0}
    overall = max((c["level"] for c in checks), key=lambda l: order[l])
    if order[overall] < 1:
        overall = "OK"
    return m, checks, overall


def self_test(th):
    H = Hasher(b"test-salt")
    ok = True

    def peer(key, ip, inbound=False, lat=50, up=7200, ver="1.0.9", dom=None):
        p = {"public_key": key, "address": ip, "inbound": inbound, "latency": lat, "uptime": up, "version": ver}
        if dom:
            p["server_domain"] = dom
        return redact_peer(p, H)

    def sample(t, peers, pd=0):
        return {"t": f"T{t}", "epoch": t, "server_info": {"build_version": "1.0.9", "peer_disconnects": str(pd),
                                                          "peer_disconnects_resources": "0"}, "peers": peers}
    healthy = [peer(f"k{i}", f"10.{i}.0.1:2559", inbound=i % 2 == 0, dom=f"d{i}.example") for i in range(12)]
    s = [sample(i * 200, healthy, 5) for i in range(11)]
    _, _, ov = analyse(s, None, None, None, th)
    cases = [("healthy 12 peers, 2000 s window", ov, "OK")]
    low = [sample(i * 200, healthy[:4], 5) for i in range(11)]
    cases.append(("4 peers -> CRIT", analyse(low, None, None, None, th)[2], "CRIT"))
    noout = [peer(f"k{i}", f"10.{i}.0.1:2559", inbound=True) for i in range(12)]
    cases.append(("0 outbound -> CRIT", analyse([sample(i * 200, noout) for i in range(11)], None, None, None, th)[2], "CRIT"))
    churn = []
    for i in range(11):
        ps = [peer(f"k{i}-{j}", f"10.{j}.{i}.1:2559", inbound=j % 2 == 0) for j in range(12)]
        churn.append(sample(i * 200, ps, 5 + 12 * i))
    mc, cc, ovc = analyse(churn, None, None, None, th)
    cases.append(("all peers replaced every sample -> CRIT churn", next(c["level"] for c in cc if c["check"] == "peer_leaves_per_h"), "CRIT"))
    short = [sample(i * 10, healthy) for i in range(3)]
    cases.append(("30 s window -> churn INSUFFICIENT_DATA",
                  next(c["level"] for c in analyse(short, None, None, None, th)[1] if c["check"] == "peer_leaves_per_h"),
                  "INSUFFICIENT_DATA"))
    same = [peer(f"k{i}", f"10.0.0.{i}:2559", inbound=i % 2 == 0) for i in range(12)]
    cases.append(("12 peers in one /24 -> WARN",
                  next(c["level"] for c in analyse([sample(i * 200, same) for i in range(11)], None, None, None, th)[1]
                       if c["check"] == "same_prefix_pct"), "WARN"))
    cases.append(("ipv4-mapped IPv6 hashes like IPv4", H.ip_parts("[::ffff:10.1.2.3]:2559")[0] == H.ip_parts("10.1.2.3:51235")[0], True))
    raw = json.dumps(redact_peer({"public_key": "n9SecretNodeKey", "address": "10.9.8.7:2559"}, H))
    cases.append(("no clear-text IP or key after redaction", "10.9.8.7" not in raw and "n9Secret" not in raw, True))
    for name, got, want in cases:
        good = got == want
        ok &= good
        print(f"  [{'PASS' if good else 'FAIL'}] {name}: got {got}")
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--samples", type=int, default=30)
    ap.add_argument("--interval", type=float, default=60)
    ap.add_argument("--out", default="./peer_overlay_run")
    ap.add_argument("--container", default=os.environ.get("POH_CONTAINER", "postfiatd"))
    ap.add_argument("--rpc-url", default=os.environ.get("POH_RPC_URL"))
    ap.add_argument("--vhs", default=os.environ.get("POH_VHS", "https://vhs.testnet.postfiat.org"))
    ap.add_argument("--thresholds")
    ap.add_argument("--timeout", type=int, default=15)
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--version", action="version", version=VERSION)
    a = ap.parse_args()
    th = dict(DEFAULT_THRESHOLDS)
    if a.thresholds:
        with open(a.thresholds) as f:
            th.update(json.load(f))
    if a.self_test:
        print(f"peer_overlay_health {VERSION} self-test")
        sys.exit(0 if self_test(th) else 3)

    os.makedirs(a.out, exist_ok=True)
    salt_path = os.path.join(a.out, "salt.key")
    if os.path.exists(salt_path):
        salt = open(salt_path, "rb").read()
    else:
        salt = secrets.token_bytes(32)
        fd = os.open(salt_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        os.write(fd, salt)
        os.close(fd)
    H = Hasher(salt)

    def vhs_fetch():
        if not a.vhs:
            return None, None, "disabled"
        try:
            d = http_json(a.vhs.rstrip("/") + "/v1/network/topology", a.timeout)
            links = d.get("link_count", len(d.get("links") or []) if "links" in d else None)
            return redact_vhs(d.get("nodes") or [], H), links, None
        except Exception as e:  # network errors are reported, not fatal
            return None, None, f"{type(e).__name__}: {e}"

    started = utcnow()
    vhs_start, links_start, vhs_err1 = vhs_fetch()
    vhs_t1 = utcnow()
    samples, self_id, errors = [], None, []
    for i in range(a.samples):
        t_next = time.time() + a.interval
        try:
            s, self_id = take_sample(a, H, self_id)
            samples.append(s)
            print(f"{s['t']} sample {i + 1}/{a.samples}: peers={len(s['peers'])} "
                  f"in={sum(1 for p in s['peers'] if p.get('inbound'))} state={s['server_info']['server_state']}",
                  flush=True)
        except Exception as e:
            errors.append({"t": utcnow(), "error": f"{type(e).__name__}: {e}"})
            print(f"{utcnow()} sample {i + 1} ERROR {e}", flush=True)
        if i < a.samples - 1:
            time.sleep(max(0, t_next - time.time()))
    vhs_end, links_end, vhs_err2 = vhs_fetch()
    vhs_t2 = utcnow()
    if not samples:
        print("no samples collected", file=sys.stderr)
        sys.exit(3)
    m, checks, overall = analyse(samples, vhs_start, vhs_end, self_id, th)
    if m.get("vhs"):
        m["vhs"]["vhs_links_reported"] = links_end if links_end is not None else links_start
        for c in checks:
            if c["check"] == "vhs_peer_links":
                c["note"] = (f"VHS topology returned link_count={m['vhs']['vhs_links_reported']}: no edge data, "
                             "so the local peer set cannot be checked against VHS edges")
    raw = {"tool": "peer_overlay_health", "version": VERSION, "started": started, "finished": utcnow(),
           "args": {"samples": a.samples, "interval": a.interval, "container": a.container,
                    "rpc": "rpc_url" if a.rpc_url else "docker_exec", "vhs": a.vhs},
           "thresholds": th, "self_id": self_id,
           "redaction": "ids = HMAC-SHA256(per-run salt, value)[:10]; p- node key, ip- address, net- /24 or /48; "
                        "VHS geo below country dropped; pubkey_validator not stored",
           "vhs_start": {"t": vhs_t1, "error": vhs_err1, "link_count": links_start, "nodes": vhs_start},
           "vhs_end": {"t": vhs_t2, "error": vhs_err2, "link_count": links_end, "nodes": vhs_end},
           "samples": samples, "sample_errors": errors,
           "metrics": m, "checks": checks, "overall": overall}
    with open(os.path.join(a.out, "raw.json"), "w") as f:
        json.dump(raw, f, separators=(",", ":"), sort_keys=True)
        f.write("\n")

    print(f"\npeer_overlay_health {VERSION}  {started} .. {raw['finished']}  samples={len(samples)} "
          f"window={m['window_s']} s  self={self_id}")
    pc = m["peer_count"]
    print(f"peers min/median/max/last {pc['min']}/{pc['median']}/{pc['max']}/{pc['last']}   inbound last {m['inbound']['last']} "
          f"outbound last {m['outbound']['last']}   versions {m['versions_last']} (own {m['own_version']})")
    print(f"latency ms p50 {m['latency_ms']['p50']} p90 {m['latency_ms']['p90']} max {m['latency_ms']['max']} "
          f"(n={m['latency_ms']['n']})   peer uptime median {m['peer_uptime_last_s']['median']} s, "
          f"<1h {m['peer_uptime_last_s']['under_1h']}, >24h {m['peer_uptime_last_s']['over_24h']}")
    ch = m["churn"]
    print(f"churn joins {ch['joins']} leaves {ch['leaves']} leaves/h {ch['leaves_per_h']}  "
          f"peer_disconnects +{ch.get('peer_disconnects_delta')} (resources +{ch.get('peer_disconnects_resources_delta')}, "
          f"total since start {ch.get('peer_disconnects_total_since_start')})")
    co = m["concentration"]
    print(f"concentration: {co['distinct_prefixes']} distinct prefixes, top prefix {co['top_prefix_peers']} peers "
          f"({co['top_prefix_pct']}%), domains declared by {co['peers_with_domain']} peers, top domain "
          f"{co['top_domain']} x{co['top_domain_peers']}")
    if m["vhs"]:
        v = m["vhs"]
        print(f"VHS: {v['nodes']} nodes, knows {v['local_peers_known_to_vhs']}/{pc['last']} local peers "
              f"({v['local_peers_known_pct']}%), countries {v['matched_peer_countries']}, self in VHS {v['self_in_vhs']} "
              f"{v['self_vhs_view']}, VHS versions {v['vhs_versions']}, link_count {v['vhs_links_reported']}")
    else:
        print(f"VHS: unavailable ({vhs_err1} / {vhs_err2})")
    print("\ncheck                      value        level              note")
    for c in checks:
        print(f"{c['check']:<26} {str(c['value']):<12} {c['level']:<18} {c['note']}")
    print(f"OVERALL: {overall}   sample errors: {len(errors)}")
    sys.exit({"OK": 0, "WARN": 1, "CRIT": 2}.get(overall, 0))


if __name__ == "__main__":
    main()
