#!/usr/bin/env python3
"""peerport_audit.py - read-only audit of what a Post Fiat (rippled-family) validator's
PUBLIC peer port (default 2559) exposes: /crawl, /health, /vl and the TLS handshake.

Python 3.8+ standard library only. It never changes anything on the node.

Subcommands
  probe    --host H [--port 2559] [--vantage NAME] [--timeout 10] --out capture.json
           At most 5 connections: 1 TLS handshake, GET /crawl, GET /health, GET /vl and,
           if /crawl names a validator-list publisher, GET /vl/<publisher key>.
           The capture holds the raw responses (IPs, keys). Keep it private.
  analyze  capture.json [--json report.json] [--md table.md]
           Grades every exposure. The report and table are redacted
           (IPs -> a.x.x.x, node keys -> first6...last4).
           Exit code: 0 PASS (nothing above LOW), 1 WARN (MEDIUM), 2 FAIL (HIGH), 3 error.
  compare  report_a.json report_b.json
           Lists findings that differ between two vantage points.
  selftest [--fixtures DIR]
           Runs the offline fixtures, including negative controls. Exit 0 only if every case passes.
"""
import argparse
import hashlib
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import sys
import time

TOOL_VERSION = "1.0.0"
SEV_ORDER = {"INFO": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3}

# Ranges that should never appear in a public response. TEST-NET ranges (192.0.2.0/24 etc.)
# are deliberately NOT listed: they stand in for public addresses in fixtures.
PRIVATE_NETS = [ipaddress.ip_network(n) for n in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "169.254.0.0/16",
    "100.64.0.0/10", "0.0.0.0/8", "fc00::/7", "fe80::/10", "::1/128")]
IPV4_RE = re.compile(r"(?<![0-9.])(\d{1,3}(?:\.\d{1,3}){3})(?![0-9])")
NODEKEY_RE = re.compile(r"\bn[0-9A-Za-z]{45,55}\b")   # broader than base58 on purpose
OK_TLS = ("TLSv1.2", "TLSv1.3")
TELEMETRY_FIELDS = ("uptime", "load_factor", "load_factor_server", "io_latency_ms",
                    "state_accounting", "peer_disconnects", "peer_disconnects_resources",
                    "initial_sync_duration_us", "server_state_duration_us", "jq_trans_overflow",
                    "complete_ledgers")


# ---------------------------------------------------------------- redaction
def is_private_ip(text):
    try:
        ip = ipaddress.ip_address(text.strip("[]"))
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return any(ip in n for n in PRIVATE_NETS if n.version == ip.version)


def redact_ip(text):
    try:
        ip = ipaddress.ip_address(text.strip("[]"))
    except ValueError:
        return "<ip>"
    if ip.version == 4:
        tag = " (private)" if is_private_ip(text) else ""
        return "%s.x.x.x%s" % (str(ip).split(".")[0], tag)
    return str(ip).split(":")[0] + ":x::x" + (" (private)" if is_private_ip(text) else "")


def redact_key(k):
    return k[:6] + "..." + k[-4:] if isinstance(k, str) and len(k) > 12 else k


IPV6_RE = re.compile(r"(?<![0-9A-Za-z:])([0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,7})(?![0-9A-Za-z:])")


def _v6(m):
    try:
        ipaddress.IPv6Address(m.group(1))
        return redact_ip(m.group(1))
    except ValueError:
        return m.group(1)


def redact_text(s):
    s = IPV6_RE.sub(_v6, s)
    s = IPV4_RE.sub(lambda m: redact_ip(m.group(1)) if _valid_v4(m.group(1)) else m.group(1), s)
    return NODEKEY_RE.sub(lambda m: redact_key(m.group(0)), s)


def _valid_v4(t):
    try:
        ipaddress.IPv4Address(t)
        return True
    except ValueError:
        return False


def walk_strings(obj, path=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from walk_strings(v, "%s.%s" % (path, k) if path else str(k))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from walk_strings(v, "%s[%d]" % (path, i))
    elif isinstance(obj, str):
        yield path, obj


def ip_literals(s):
    out = [m.group(1) for m in IPV4_RE.finditer(s) if _valid_v4(m.group(1))]
    # IPv6 literals only where the whole value is an address (e.g. a peer "ip" field)
    core = s.strip()
    if ":" in core and not out:
        cand = core[1:core.index("]")] if core.startswith("[") and "]" in core else core
        try:
            ipaddress.IPv6Address(cand)
            out.append(cand)
        except ValueError:
            pass
    return out


# ---------------------------------------------------------------- probe
def _ctx():
    c = ssl.create_default_context()
    c.check_hostname = False
    c.verify_mode = ssl.CERT_NONE   # peer ports use self-signed certificates
    return c


def probe_tls(host, port, timeout):
    t0 = time.time()
    with socket.create_connection((host, port), timeout=timeout) as raw:
        with _ctx().wrap_socket(raw, server_hostname=None) as s:
            der = s.getpeercert(binary_form=True) or b""
            return {"version": s.version(), "cipher": s.cipher()[0],
                    "cert_sha256": hashlib.sha256(der).hexdigest(), "cert_der_bytes": len(der),
                    "elapsed_ms": round((time.time() - t0) * 1000, 1)}


def probe_get(host, port, path, timeout):
    t0 = time.time()
    conn = http.client.HTTPSConnection(host, port, timeout=timeout, context=_ctx())
    try:
        conn.request("GET", path, headers={"User-Agent": "peerport-audit/" + TOOL_VERSION,
                                           "Connection": "close"})
        r = conn.getresponse()
        body = r.read(2_000_000).decode("utf-8", "replace")
        return {"status": r.status, "headers": {k: v for k, v in r.getheaders()},
                "body": body, "elapsed_ms": round((time.time() - t0) * 1000, 1)}
    finally:
        conn.close()


def cmd_probe(a):
    cap = {"tool": "peerport_audit", "tool_version": TOOL_VERSION, "vantage": a.vantage,
           "target_port": a.port, "captured_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "endpoints": {}, "requests": 0}
    try:
        cap["tls"] = probe_tls(a.host, a.port, a.timeout)
    except Exception as e:  # noqa: BLE001 - recorded, graded as an error finding
        cap["tls"] = {"error": "%s: %s" % (type(e).__name__, e)}
    cap["requests"] += 1
    for path in ("/crawl", "/health", "/vl"):
        try:
            cap["endpoints"][path] = probe_get(a.host, a.port, path, a.timeout)
        except Exception as e:  # noqa: BLE001
            cap["endpoints"][path] = {"error": "%s: %s" % (type(e).__name__, e)}
        cap["requests"] += 1
    pub = publisher_key(cap)
    if pub:
        p = "/vl/" + pub
        try:
            cap["endpoints"]["/vl/<publisher>"] = dict(probe_get(a.host, a.port, p, a.timeout), path=p)
        except Exception as e:  # noqa: BLE001
            cap["endpoints"]["/vl/<publisher>"] = {"error": "%s: %s" % (type(e).__name__, e)}
        cap["requests"] += 1
    with open(a.out, "w") as f:
        json.dump(cap, f, indent=1, sort_keys=True)
    print("wrote %s (%d connections, vantage=%s)" % (a.out, cap["requests"], a.vantage))
    return 0


def crawl_json(cap):
    ep = cap.get("endpoints", {}).get("/crawl", {})
    if ep.get("status") != 200:
        return None
    try:
        return json.loads(ep.get("body", ""))
    except ValueError:
        return None


def publisher_key(cap):
    d = crawl_json(cap) or {}
    for pl in d.get("unl", {}).get("publisher_lists", []) or []:
        k = pl.get("pubkey_publisher")
        if isinstance(k, str) and re.fullmatch(r"[0-9A-Fa-f]{66}", k):
            return k
    return None


# ---------------------------------------------------------------- analyze
def analyze(cap):
    F = []

    def add(fid, endpoint, field, value, sev, risk, rec):
        F.append({"id": fid, "endpoint": endpoint, "field": field,
                  "value": redact_text(str(value)), "severity": sev, "risk": risk,
                  "recommendation": rec})

    tls = cap.get("tls", {})
    if "error" in tls:
        add("TLS_UNREACHABLE", "TLS", "handshake", tls["error"], "INFO",
            "Port did not complete a TLS handshake from this vantage point.",
            "Check firewall / the [port_peer] stanza if peers should reach this node.")
    else:
        if tls.get("version") not in OK_TLS:
            add("TLS_PROTO_OLD", "TLS", "version", tls.get("version"), "HIGH",
                "Protocol older than TLS 1.2 accepted on the peer port.",
                "Run a current postfiatd build; old OpenSSL builds negotiate weak protocols.")
        add("TLS_INFO", "TLS", "version/cipher/cert",
            "%s %s cert_sha256=%s..." % (tls.get("version"), tls.get("cipher"),
                                         str(tls.get("cert_sha256"))[:16]), "INFO",
            "Self-signed peer certificate (normal for the peer protocol).", "None.")

    # private / internal IPs anywhere in any body or header
    seen = set()
    for name, ep in sorted(cap.get("endpoints", {}).items()):
        texts = [("header:" + k, v) for k, v in ep.get("headers", {}).items()]
        try:   # JSON body: check every string value with its path
            texts += [("body." + p, v) for p, v in walk_strings(json.loads(ep.get("body") or "null"))]
        except ValueError:   # plain-text body: scan it whole
            texts.append(("body", ep.get("body", "")))
        for field, t in texts:
            for ip in ip_literals(t):
                if is_private_ip(ip) and (name, ip) not in seen:
                    seen.add((name, ip))
                    add("PRIVATE_IP", name, field, ip, "HIGH",
                        "Internal/private address published on the internet; reveals network layout "
                        "(NAT, Docker bridge, VPC) and peers on private links.",
                        "Set [peer_private] 1 for nodes behind private links, or [crawl] overlay = 0; "
                        "make sure no private peers are listed in [ips_fixed] of a public node.")

    for name, ep in sorted(cap.get("endpoints", {}).items()):
        srv = ep.get("headers", {}).get("Server") or ep.get("headers", {}).get("server")
        if srv and re.search(r"\d+\.\d+", srv):
            add("SERVER_HEADER_VERSION", name, "header:Server", srv, "LOW",
                "Exact build version in every HTTP response; lets a scanner match known bugs.",
                "Not configurable in postfiatd; keep the build current (the version is public via "
                "/crawl and the peer handshake anyway).")
            break

    ep = cap.get("endpoints", {}).get("/crawl", {})
    if "error" in ep:
        add("CRAWL_UNREACHABLE", "/crawl", "-", ep["error"], "INFO", "No answer.", "None.")
    elif ep.get("status") != 200:
        add("CRAWL_CLOSED", "/crawl", "status", ep.get("status"), "INFO",
            "Crawl endpoint not served (disabled or filtered).", "None (most private setting).")
    else:
        d = crawl_json(cap)
        if d is None:
            add("CRAWL_UNPARSEABLE", "/crawl", "body", "non-JSON", "LOW",
                "Unexpected body on /crawl.", "Inspect manually.")
            d = {}
        sections = sorted(k for k in d if k != "version")
        add("CRAWL_OPEN", "/crawl", "sections", ",".join(sections), "INFO",
            "Crawl endpoint answers anonymous requests (rippled default, used by network maps).",
            "Keep if you want to appear on network crawlers; otherwise [crawl] 0.")
        s = d.get("server", {})
        if s.get("pubkey_validator") not in (None, "", "none"):
            add("CRAWL_VALIDATOR_KEY", "/crawl", "server.pubkey_validator", s["pubkey_validator"],
                "MEDIUM", "Ties this IP address to the validator's public identity, so a UNL "
                "validator can be found and targeted (e.g. DDoS) directly.",
                "[crawl] server = 0 (hides the server block), or run the validator behind "
                "public hub nodes with [peer_private] 1.")
        if s.get("build_version"):
            add("CRAWL_BUILD_VERSION", "/crawl", "server.build_version", s["build_version"], "LOW",
                "Exact version disclosed.", "Keep current; [crawl] server = 0 hides it here.")
        tel = [f for f in TELEMETRY_FIELDS if f in s]
        if tel:
            add("CRAWL_OPS_TELEMETRY", "/crawl", "server." + "|".join(tel),
                "uptime=%s load_factor=%s peers=%s" % (s.get("uptime"), s.get("load_factor"), s.get("peers")),
                "LOW", "Uptime, load and state history reveal restarts and maintenance windows "
                "(when the node is most fragile).", "[crawl] server = 0.")
        non_peer = [p for p in s.get("ports", []) if "peer" not in (p.get("protocol") or [])]
        if non_peer:
            add("CRAWL_PORTS_NONPEER", "/crawl", "server.ports",
                ",".join("%s/%s" % (p.get("port"), "+".join(p.get("protocol") or [])) for p in non_peer),
                "LOW", "Lists the node's other (admin/client) ports. Harmless if they are bound to "
                "127.0.0.1, but tells a scanner where to look.",
                "Confirm with `ss -ltn` that these ports are bound to 127.0.0.1; [crawl] server = 0 hides the list.")
        act = (d.get("overlay") or {}).get("active") or []
        with_ip = [p for p in act if p.get("ip")]
        if with_ip:
            add("CRAWL_PEER_IPS", "/crawl", "overlay.active[].ip",
                "%d of %d peers listed with IP, e.g. %s" % (len(with_ip), len(act), with_ip[0]["ip"]),
                "MEDIUM", "Publishes who this validator talks to (network topology), including "
                "peers' addresses and versions.",
                "[crawl] overlay = 0; peers that set [peer_private] 1 are hidden by their own choice.")
        for i, pl in enumerate((d.get("unl") or {}).get("publisher_lists") or []):
            u = str(pl.get("uri", ""))
            if ip_literals(u):
                add("CRAWL_UNL_SOURCE_IP", "/crawl", "unl.publisher_lists[%d].uri" % i, u, "LOW",
                    "Shows the peer address the validator list was relayed from.",
                    "[crawl] unl = 0.")
        if d.get("unl"):
            add("CRAWL_UNL", "/crawl", "unl", "validator_sites=%d publisher_lists=%d" % (
                len(d["unl"].get("validator_sites") or []), len(d["unl"].get("publisher_lists") or [])),
                "INFO", "Validator-list configuration (public information).", "None needed.")

    ep = cap.get("endpoints", {}).get("/health", {})
    if "error" in ep:
        add("HEALTH_UNREACHABLE", "/health", "-", ep["error"], "INFO", "No answer.", "None.")
    else:
        try:
            info = (json.loads(ep.get("body") or "{}") or {}).get("info", {})
        except ValueError:
            info = {}
        if info:
            add("HEALTH_DETAIL", "/health", "info", ",".join(sorted(info)), "LOW",
                "Unhealthy node publishes which check fails (state, ledger age, peers, load).",
                "Expected rippled behaviour; filter /health at a reverse proxy if this matters.")
        add("HEALTH_STATUS", "/health", "status", ep.get("status"), "INFO",
            "Health endpoint is public (200 healthy, 503 warning/critical).",
            "Useful for external monitoring; keep.")

    for name in ("/vl", "/vl/<publisher>"):
        ep = cap.get("endpoints", {}).get(name)
        if not ep:
            continue
        if "error" in ep:
            add("VL_UNREACHABLE", name, "-", ep["error"], "INFO", "No answer.", "None.")
        elif ep.get("status") == 200:
            add("VL_SERVED", name, "status", 200, "INFO",
                "Node re-serves the signed validator list (public data, helps peers bootstrap).",
                "None needed.")
        else:
            add("VL_NOT_SERVED", name, "status", ep.get("status"), "INFO",
                "Validator list not served at this path.", "None.")

    worst = max([SEV_ORDER[f["severity"]] for f in F] or [0])
    status = "FAIL" if worst >= 3 else "WARN" if worst == 2 else "PASS"
    F.sort(key=lambda f: (-SEV_ORDER[f["severity"]], f["id"], f["endpoint"]))
    return {"tool": "peerport_audit", "tool_version": TOOL_VERSION,
            "vantage": cap.get("vantage"), "captured_utc": cap.get("captured_utc"),
            "connections": cap.get("requests"), "status": status,
            "counts": {s: sum(1 for f in F if f["severity"] == s) for s in SEV_ORDER},
            "findings": F}


def to_md(rep):
    out = ["Vantage: %s  captured %s  status **%s**  connections %s" % (
        rep["vantage"], rep["captured_utc"], rep["status"], rep["connections"]), "",
        "| Severity | ID | Endpoint | Field | Value (redacted) | Risk | Recommendation |",
        "| --- | --- | --- | --- | --- | --- | --- |"]
    for f in rep["findings"]:
        out.append("| %s | %s | %s | %s | %s | %s | %s |" % tuple(
            str(f[k]).replace("|", "/") for k in
            ("severity", "id", "endpoint", "field", "value", "risk", "recommendation")))
    return "\n".join(out) + "\n"


def exit_code(status):
    return {"PASS": 0, "WARN": 1, "FAIL": 2}[status]


def cmd_analyze(a):
    with open(a.capture) as f:
        rep = analyze(json.load(f))
    if a.json:
        with open(a.json, "w") as f:
            json.dump(rep, f, indent=1)
    md = to_md(rep)
    if a.md:
        with open(a.md, "w") as f:
            f.write(md)
    print(md)
    return exit_code(rep["status"])


def cmd_compare(a):
    reps = []
    for p in (a.a, a.b):
        with open(p) as f:
            reps.append(json.load(f))
    keys = [{(f["id"], f["endpoint"], f["field"]): f for f in r["findings"]} for r in reps]
    va, vb = reps[0]["vantage"], reps[1]["vantage"]
    print("compare %s (%s) vs %s (%s)" % (va, reps[0]["status"], vb, reps[1]["status"]))
    diff = 0
    for k in sorted(set(keys[0]) | set(keys[1])):
        fa, fb = keys[0].get(k), keys[1].get(k)
        if fa is None or fb is None:
            diff += 1
            print("ONLY_IN_%s %s %s %s" % (va if fb is None else vb, *k))
        elif fa["severity"] != fb["severity"]:
            diff += 1
            print("SEVERITY_DIFF %s %s %s: %s vs %s" % (*k, fa["severity"], fb["severity"]))
        elif fa["value"] != fb["value"]:
            print("VALUE_DIFF %s %s %s: %r vs %r" % (*k, fa["value"], fb["value"]))
    print("finding-set differences: %d" % diff)
    return 0


# ---------------------------------------------------------------- selftest
def cmd_selftest(a):
    fdir = a.fixtures or os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
    with open(os.path.join(fdir, "expected.json")) as f:
        expected = json.load(f)
    failed = 0
    for case in expected["cases"]:
        name = case["file"]
        try:
            with open(os.path.join(fdir, name)) as f:
                cap = json.load(f)
            rep = analyze(cap)
            ids = sorted({x["id"] for x in rep["findings"]})
            problems = []
            if rep["status"] != case["status"]:
                problems.append("status %s != %s" % (rep["status"], case["status"]))
            if exit_code(rep["status"]) != case["exit"]:
                problems.append("exit %d != %d" % (exit_code(rep["status"]), case["exit"]))
            if ids != sorted(case["ids"]):
                problems.append("ids %s != %s" % (ids, sorted(case["ids"])))
            blob = json.dumps(rep) + to_md(rep)
            leaks = [s for s in case.get("must_not_leak", []) if s in blob]
            if leaks:
                problems.append("raw value leaked into report: %s" % leaks)
        except Exception as e:  # noqa: BLE001 - a crash is a case failure, not a stop
            problems = ["exception %s: %s" % (type(e).__name__, e)]
        ok = not problems
        failed += not ok
        print("CASE %-4s %-28s %-8s %s" % ("PASS" if ok else "FAIL", name,
                                            case.get("kind", ""), "; ".join(problems)))
    print("selftest: %d/%d cases passed" % (len(expected["cases"]) - failed, len(expected["cases"])))
    return 1 if failed else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("probe")
    p.add_argument("--host", required=True)
    p.add_argument("--port", type=int, default=2559)
    p.add_argument("--vantage", default="unnamed")
    p.add_argument("--timeout", type=float, default=10)
    p.add_argument("--out", required=True)
    p = sub.add_parser("analyze")
    p.add_argument("capture")
    p.add_argument("--json")
    p.add_argument("--md")
    p = sub.add_parser("compare")
    p.add_argument("a")
    p.add_argument("b")
    p = sub.add_parser("selftest")
    p.add_argument("--fixtures")
    a = ap.parse_args()
    try:
        return {"probe": cmd_probe, "analyze": cmd_analyze, "compare": cmd_compare,
                "selftest": cmd_selftest}[a.cmd](a)
    except (OSError, ValueError) as e:
        print("error: %s" % e, file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
