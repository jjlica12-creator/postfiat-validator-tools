#!/usr/bin/env python3
"""dep_probe.py - external dependency map and reachability probe for a validator host.

Read-only. Python 3 standard library only.

  collect DIR   save a snapshot folder: validator-list sites and refresh state,
                DNS resolvers, time sources and sync state, and for each
                configured endpoint a DNS / TCP / TLS / HTTP measurement.
  audit DIR     grade a snapshot offline: PASS / WARN / FAIL / UNKNOWN per
                dependency check, with the threshold used and a
                "what breaks if this is down" line. Writes result.json and
                result.txt into DIR (or --out).

Missing or unreadable data always grades UNKNOWN, never PASS.
Exit code of audit: 0 all PASS, 1 worst is WARN, 3 worst is UNKNOWN, 2 any FAIL.
IP addresses are never stored: they are replaced by <ip:CLASS#N> placeholders.
"""
import argparse
import ipaddress
import json
import os
import re
import shlex
import socket
import ssl
import subprocess
import sys
import time
import calendar
from urllib.parse import urlsplit

VERSION = "1.0.0"

THRESHOLDS = {
    "vl_refresh_ok_status": ["accepted", "same_sequence"],
    "vl_refresh_age_warn_intervals": 3,     # WARN if last refresh older than 3 refresh intervals
    "vl_refresh_age_fail_intervals": 12,    # FAIL if older than 12 refresh intervals
    "resolvers_warn_below": 2,              # WARN with exactly 1 upstream resolver, FAIL with 0
    "clock_offset_warn_s": 0.1,
    "clock_offset_fail_s": 1.0,
    "clock_ref_age_warn_s": 4096,           # WARN if the last clock update is older than this
    "time_sources_warn_below": 2,           # WARN with exactly 1 reachable source, FAIL with 0
    "dns_warn_ms": 500,
    "dns_fail_ms": 3000,
    "connect_warn_ms": 1500,                # TCP + TLS handshake
    "connect_fail_ms": 6000,
    "cert_warn_days": 21,
    "cert_fail_days": 7,
}

IMPACT = {
    "unl_site": "The node cannot refresh its validator list. It keeps using the cached list until "
                "that list expires; after expiry it stops trusting validators and stops validating.",
    "dns": "No name lookups: validator-list refresh, fixed peers given by name, monitoring and "
           "alerts all fail. Existing peer connections by address keep working.",
    "time": "The host clock drifts. A clock more than a few seconds off makes the node's proposals "
            "and validations look late or early to peers, so agreement drops.",
    "public_rpc": "Operator cross-checks against the public RPC fail. The validator itself is not affected.",
    "vhs": "Agreement and Dynamic UNL monitoring read stale or no data. The validator itself is not affected.",
    "explorer": "Scoring-round and explorer checks fail. The validator itself is not affected.",
    "alert": "Alerts cannot be delivered: a real outage would go unnoticed. The validator itself is not affected.",
    "other": "Operator-defined dependency; see the endpoints file.",
}

DEFAULT_ENDPOINTS = [
    {"name": "public_rpc", "role": "public_rpc", "url": "https://rpc.testnet.postfiat.org/", "ok_http": [400]},
    {"name": "vhs", "role": "vhs", "url": "https://vhs.testnet.postfiat.org/v1/health"},
    {"name": "explorer", "role": "explorer", "url": "https://explorer.testnet.postfiat.org/"},
    {"name": "alert_api", "role": "alert", "url": "https://api.telegram.org/"},
]

DEFAULT_VL_CMD = ("docker exec postfiatd curl -s -m 10 localhost:5005 "
                  "-d '{\"method\":\"validator_list_sites\"}'")

SEVERITY = {"PASS": 0, "WARN": 1, "UNKNOWN": 2, "FAIL": 3}
EXIT = {"PASS": 0, "WARN": 1, "UNKNOWN": 3, "FAIL": 2}


# ----------------------------------------------------------------- redaction
class Redactor:
    """Replaces IP address literals by <ip:CLASS#N>; the same address keeps its number."""

    def __init__(self):
        self.seen = {}

    @staticmethod
    def classify(ip):
        if ip.is_loopback:
            return "loopback"
        if ip.is_link_local:
            return "link-local"
        if ip.is_private:
            return "private"
        return "public"

    def tag(self, text):
        ip = ipaddress.ip_address(text)
        key = str(ip)
        if key not in self.seen:
            self.seen[key] = "<ip:%s#%d>" % (self.classify(ip), len(self.seen) + 1)
        return self.seen[key]

    def line(self, line):
        out = []
        for tok in re.split(r"(\s+|[()\[\],;])", line):
            core = tok.split("%")[0]
            try:
                if ("." in core or core.count(":") >= 2) and core:
                    out.append(self.tag(core))
                    continue
            except ValueError:
                pass
            out.append(tok)
        return "".join(out)

    def text(self, text):
        return "".join(self.line(l) for l in text.splitlines(True))


def run_cmd(argv, timeout=15):
    try:
        p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=timeout, universal_newlines=True)
        return p.returncode, p.stdout, p.stderr.strip()[:200]
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, "", "%s: %s" % (type(e).__name__, e)


# ------------------------------------------------------------------- collect
def probe_endpoint(ep, red, timeout=8.0):
    """One DNS lookup, one TCP connect, one TLS handshake, one HTTP GET."""
    u = urlsplit(ep["url"])
    host = u.hostname
    https = u.scheme == "https"
    port = u.port or (443 if https else 80)
    path = (u.path or "/") + (("?" + u.query) if u.query else "")
    r = {"name": ep["name"], "role": ep.get("role", "other"), "url": ep["url"],
         "ok_http": ep.get("ok_http", []), "https": https,
         "dns_ms": None, "dns_error": None, "addresses": None,
         "tcp_ms": None, "tls_ms": None, "connect_error": None, "tls_version": None,
         "cert_not_after": None, "cert_not_after_epoch": None,
         "http_status": None, "http_ms": None, "http_error": None}
    if "impact" in ep:
        r["impact"] = ep["impact"]
    t = time.monotonic()
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as e:
        r["dns_error"] = "%s: %s" % (type(e).__name__, e)
        return r
    r["dns_ms"] = round((time.monotonic() - t) * 1000, 1)
    addrs = []
    for i in infos:
        a = i[4][0]
        if a not in addrs:
            addrs.append(a)
    r["addresses"] = [red.tag(a) for a in addrs]
    sock = None
    try:
        t = time.monotonic()
        sock = socket.create_connection((addrs[0], port), timeout=timeout)
        r["tcp_ms"] = round((time.monotonic() - t) * 1000, 1)
        if https:
            ctx = ssl.create_default_context()
            t = time.monotonic()
            sock = ctx.wrap_socket(sock, server_hostname=host)
            r["tls_ms"] = round((time.monotonic() - t) * 1000, 1)
            r["tls_version"] = sock.version()
            na = (sock.getpeercert() or {}).get("notAfter")
            if na:
                r["cert_not_after"] = na
                r["cert_not_after_epoch"] = int(ssl.cert_time_to_seconds(na))
    except (OSError, ssl.SSLError) as e:
        r["connect_error"] = red.line("%s: %s" % (type(e).__name__, e))[:200]
        if sock:
            sock.close()
        return r
    try:
        t = time.monotonic()
        req = "GET %s HTTP/1.1\r\nHost: %s\r\nUser-Agent: dep-probe/%s\r\nAccept: */*\r\nConnection: close\r\n\r\n" % (path, host, VERSION)
        sock.sendall(req.encode("ascii"))
        buf = b""
        while b"\r\n" not in buf and len(buf) < 4096:
            chunk = sock.recv(1024)
            if not chunk:
                break
            buf += chunk
        m = re.match(rb"HTTP/\d\.\d (\d{3})", buf)
        if m:
            r["http_status"] = int(m.group(1))
            r["http_ms"] = round((time.monotonic() - t) * 1000, 1)
        else:
            r["http_error"] = "no HTTP status line"
    except (OSError, ssl.SSLError) as e:
        r["http_error"] = red.line("%s: %s" % (type(e).__name__, e))[:200]
    finally:
        sock.close()
    return r


def write(path, text):
    with open(path, "w") as f:
        f.write(text)


def cmd_collect(a):
    d = a.dir
    os.makedirs(d, exist_ok=True)
    red = Redactor()
    meta = {"tool": "dep_probe", "tool_version": VERSION, "collected_at": int(time.time()), "notes": []}

    # 1. validator-list sites, from the node's own RPC (read-only method)
    vl_urls = []
    if a.vl_sites_json:
        try:
            raw = open(a.vl_sites_json).read()
        except OSError as e:
            raw, _ = "", meta["notes"].append("vl_sites: %s" % type(e).__name__)
    else:
        rc, raw, err = run_cmd(shlex.split(a.vl_cmd))
        if rc != 0:
            meta["notes"].append("vl_sites command rc=%d %s" % (rc, err))
    try:
        sites = json.loads(raw)["result"]["validator_sites"]
        keep = [{k: s.get(k) for k in ("uri", "last_refresh_status", "last_refresh_time",
                                       "refresh_interval_min", "last_refresh_message")} for s in sites]
        write(os.path.join(d, "vl_sites.json"), json.dumps({"validator_sites": keep}, indent=1, sort_keys=True) + "\n")
        vl_urls = [s["uri"] for s in keep if str(s.get("uri", "")).startswith("http")]
    except (ValueError, KeyError, TypeError):
        meta["notes"].append("vl_sites: no usable validator_sites in the RPC answer (file not written)")

    # 2. resolvers: the stub file and, if systemd-resolved is in use, its upstream list
    for src, dst in (("/etc/resolv.conf", "resolv_stub.txt"),
                     ("/run/systemd/resolve/resolv.conf", "resolv_upstream.txt")):
        src = os.path.join(a.root, src.lstrip("/")) if a.root else src
        try:
            lines = []
            for l in open(src).read().splitlines():
                if l.strip().startswith("#") or not l.strip():
                    continue
                if l.split()[0] in ("search", "domain"):
                    l = "%s <%d names>" % (l.split()[0], len(l.split()) - 1)
                lines.append(red.line(l))
            write(os.path.join(d, dst), "\n".join(lines) + "\n")
        except OSError as e:
            meta["notes"].append("%s: %s" % (dst, type(e).__name__))

    # 3. time: chrony tracking + sources, timedatectl
    for argv, dst in ((["chronyc", "-n", "tracking"], "chrony_tracking.txt"),
                      (["chronyc", "-n", "sources"], "chrony_sources.txt"),
                      (["timedatectl", "show", "-p", "NTP", "-p", "NTPSynchronized"], "timedatectl.txt")):
        rc, out, err = run_cmd(argv)
        if rc == 0 and out.strip():
            out = re.sub(r"(Reference ID\s*:\s*)[0-9A-Fa-f]{8}", r"\1<refid>", out)
            write(os.path.join(d, dst), red.text(out))
        else:
            meta["notes"].append("%s: rc=%d %s" % (dst, rc, err))

    # 4. endpoints: validator-list sites found above + the configured list
    eps = [{"name": "unl_site_%d" % (i + 1), "role": "unl_site", "url": u} for i, u in enumerate(vl_urls)]
    if a.endpoints:
        eps += json.load(open(a.endpoints))
    else:
        eps += DEFAULT_ENDPOINTS
    results = [probe_endpoint(ep, red) for ep in eps]
    write(os.path.join(d, "endpoints.json"), json.dumps({"endpoints": results}, indent=1, sort_keys=True) + "\n")
    write(os.path.join(d, "meta.json"), json.dumps(meta, indent=1, sort_keys=True) + "\n")
    print("collected %d endpoint(s), %d validator-list site(s) into %s; notes: %d"
          % (len(results), len(vl_urls), d, len(meta["notes"])))
    for n in meta["notes"]:
        print("  note: " + n)
    return 0


# --------------------------------------------------------------------- audit
def read_text(d, name):
    try:
        return open(os.path.join(d, name)).read()
    except OSError:
        return None


def read_json(d, name):
    t = read_text(d, name)
    if t is None:
        return None
    try:
        return json.loads(t)
    except ValueError:
        return None


def num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def grade_hi(value, warn, fail):
    """Higher is worse. None -> UNKNOWN."""
    if value is None:
        return "UNKNOWN"
    if value >= fail:
        return "FAIL"
    if value >= warn:
        return "WARN"
    return "PASS"


def parse_vl_time(s):
    try:
        return calendar.timegm(time.strptime(str(s)[:20], "%Y-%b-%d %H:%M:%S"))
    except (ValueError, TypeError):
        return None


def audit(d, th=None):
    th = th or THRESHOLDS
    checks = []

    def add(cid, dep, role, status, detail, threshold, impact=None):
        checks.append({"id": cid, "dependency": dep, "role": role, "status": status,
                       "detail": detail, "threshold": threshold, "impact": impact or IMPACT.get(role, IMPACT["other"])})

    meta = read_json(d, "meta.json")
    now = num(meta.get("collected_at")) if isinstance(meta, dict) else None

    # --- validator-list sites
    vl = read_json(d, "vl_sites.json")
    sites = vl.get("validator_sites") if isinstance(vl, dict) else None
    thr = ("status in %s; last refresh younger than %d refresh intervals (WARN) / %d (FAIL)"
           % (th["vl_refresh_ok_status"], th["vl_refresh_age_warn_intervals"], th["vl_refresh_age_fail_intervals"]))
    if not isinstance(sites, list):
        add("vl.refresh", "validator-list sites", "unl_site", "UNKNOWN", "vl_sites.json missing or unreadable", thr)
    elif not sites:
        add("vl.refresh", "validator-list sites", "unl_site", "FAIL", "the node reports no validator-list site", thr)
    else:
        for i, s in enumerate(sites):
            s = s if isinstance(s, dict) else {}
            cid = "vl%d.refresh" % (i + 1)
            st, t, iv = s.get("last_refresh_status"), parse_vl_time(s.get("last_refresh_time")), num(s.get("refresh_interval_min"))
            if not isinstance(st, str) or t is None or iv is None or iv <= 0 or now is None:
                add(cid, str(s.get("uri")), "unl_site", "UNKNOWN",
                    "status, refresh time, interval or snapshot time missing (status=%r)" % (st,), thr)
                continue
            age_iv = (now - t) / (iv * 60.0)
            if st not in th["vl_refresh_ok_status"]:
                status = "FAIL"
            else:
                status = grade_hi(age_iv, th["vl_refresh_age_warn_intervals"], th["vl_refresh_age_fail_intervals"])
            add(cid, str(s.get("uri")), "unl_site", status,
                "status=%s, last refresh %d s before the snapshot = %.2f intervals of %g min" % (st, now - t, age_iv, iv), thr)

    # --- resolvers
    thr = "upstream resolvers: 0 FAIL, fewer than %d WARN" % th["resolvers_warn_below"]
    up, stub = read_text(d, "resolv_upstream.txt"), read_text(d, "resolv_stub.txt")
    src = "resolv_upstream.txt" if up is not None else "resolv_stub.txt"
    txt = up if up is not None else stub
    if txt is None:
        add("dns.resolvers", "DNS resolvers", "dns", "UNKNOWN", "no resolver file in the snapshot", thr)
    else:
        ns = [l.split()[1] for l in txt.splitlines() if l.split()[:1] == ["nameserver"] and len(l.split()) > 1]
        only_stub = bool(ns) and all("loopback" in n for n in ns)
        if only_stub:
            add("dns.resolvers", "DNS resolvers", "dns", "UNKNOWN",
                "%s lists only a local stub resolver; the upstream list is not in the snapshot" % src, thr)
        else:
            status = "FAIL" if not ns else ("WARN" if len(ns) < th["resolvers_warn_below"] else "PASS")
            add("dns.resolvers", "DNS resolvers", "dns", status,
                "%d upstream resolver(s) in %s: %s" % (len(ns), src, ", ".join(ns) or "none"), thr)

    # --- clock sync
    thr = ("leap status Normal; |offset| < %g s (WARN) / %g s (FAIL); last update younger than %d s (WARN)"
           % (th["clock_offset_warn_s"], th["clock_offset_fail_s"], th["clock_ref_age_warn_s"]))
    tr = read_text(d, "chrony_tracking.txt")
    f = {}
    for l in (tr or "").splitlines():
        if ":" in l:
            k, v = l.split(":", 1)
            f[k.strip()] = v.strip()
    leap = f.get("Leap status")
    m = re.match(r"([0-9.]+) seconds (fast|slow)", f.get("System time", ""))
    off = float(m.group(1)) if m else None
    try:
        ref = calendar.timegm(time.strptime(f.get("Ref time (UTC)", ""), "%a %b %d %H:%M:%S %Y"))
    except ValueError:
        ref = None
    if tr is None or leap is None or off is None or ref is None or now is None:
        add("time.sync", "clock synchronisation", "time", "UNKNOWN",
            "chrony tracking missing or incomplete (leap=%r, offset=%r, ref time %s)"
            % (leap, off, "present" if ref is not None else "missing"), thr)
    else:
        age = now - ref
        if leap != "Normal":
            status = "FAIL"
        else:
            status = grade_hi(off, th["clock_offset_warn_s"], th["clock_offset_fail_s"])
            if status == "PASS" and age >= th["clock_ref_age_warn_s"]:
                status = "WARN"
        add("time.sync", "clock synchronisation", "time", status,
            "leap=%s, offset %.9f s %s, last update %d s before the snapshot" % (leap, off, m.group(2), age), thr)

    # --- time sources
    thr = "reachable time sources (reach not 0): 0 FAIL, fewer than %d WARN" % th["time_sources_warn_below"]
    so = read_text(d, "chrony_sources.txt")
    rows = [l.split() for l in (so or "").splitlines() if re.match(r"^[\^=#][*+\-?x~ ]", l)]
    if so is None or "====" not in so or any(len(r) < 5 or not re.match(r"^[0-7]+$", r[4]) for r in rows):
        add("time.sources", "time sources", "time", "UNKNOWN", "chrony sources missing or not parseable", thr)
    else:
        reach = [r for r in rows if int(r[4], 8) != 0]
        sel = [r for r in rows if r[0][1:2] == "*"]
        status = "FAIL" if not reach else ("WARN" if len(reach) < th["time_sources_warn_below"] else "PASS")
        add("time.sources", "time sources", "time", status,
            "%d source(s) listed, %d reachable, %d selected, %d with reach 0"
            % (len(rows), len(reach), len(sel), len(rows) - len(reach)), thr)

    # --- endpoints
    ej = read_json(d, "endpoints.json")
    eps = ej.get("endpoints") if isinstance(ej, dict) else None
    if not isinstance(eps, list):
        add("endpoints", "endpoint measurements", "other", "UNKNOWN", "endpoints.json missing or unreadable", "file present")
        eps = []
    for e in eps:
        e = e if isinstance(e, dict) else {}
        name, role, url = str(e.get("name")), str(e.get("role", "other")), str(e.get("url"))
        imp = e.get("impact") or IMPACT.get(role, IMPACT["other"])
        dns_ms, tcp, tls = num(e.get("dns_ms")), num(e.get("tcp_ms")), num(e.get("tls_ms"))
        https = e.get("https")
        # dns
        thr = "lookup answered; < %d ms (WARN) / %d ms (FAIL)" % (th["dns_warn_ms"], th["dns_fail_ms"])
        if e.get("dns_error"):
            add(name + ".dns", url, role, "FAIL", "lookup failed: %s" % e["dns_error"], thr, imp)
        else:
            add(name + ".dns", url, role, grade_hi(dns_ms, th["dns_warn_ms"], th["dns_fail_ms"]),
                "lookup %s ms" % dns_ms if dns_ms is not None else "no lookup time recorded", thr, imp)
        # connect
        thr = "TCP%s connect succeeded; < %d ms (WARN) / %d ms (FAIL)" % (" + TLS" if https else "", th["connect_warn_ms"], th["connect_fail_ms"])
        if e.get("connect_error"):
            add(name + ".connect", url, role, "FAIL", "connect failed: %s" % e["connect_error"], thr, imp)
        elif tcp is None or (https and tls is None) or https not in (True, False):
            add(name + ".connect", url, role, "UNKNOWN", "not measured (tcp_ms=%r, tls_ms=%r)" % (e.get("tcp_ms"), e.get("tls_ms")), thr, imp)
        else:
            tot = tcp + (tls or 0)
            add(name + ".connect", url, role, grade_hi(tot, th["connect_warn_ms"], th["connect_fail_ms"]),
                "tcp %s ms + tls %s ms = %.1f ms, %s" % (tcp, tls, tot, e.get("tls_version")), thr, imp)
        # certificate
        if https is not False:
            thr = "certificate valid for more than %d days (WARN) / %d days (FAIL)" % (th["cert_warn_days"], th["cert_fail_days"])
            exp = num(e.get("cert_not_after_epoch"))
            cerr = str(e.get("connect_error") or "")
            if "CERTIFICATE_VERIFY_FAILED" in cerr or "CertificateError" in cerr:
                add(name + ".cert", url, role, "FAIL", "certificate rejected: %s" % cerr, thr, imp)
            elif exp is None or now is None:
                add(name + ".cert", url, role, "UNKNOWN", "no certificate end date recorded", thr, imp)
            else:
                days = (exp - now) / 86400.0
                status = "FAIL" if days <= th["cert_fail_days"] else ("WARN" if days <= th["cert_warn_days"] else "PASS")
                add(name + ".cert", url, role, status, "notAfter %s = %.1f days after the snapshot" % (e.get("cert_not_after"), days), thr, imp)
        # http
        ok = [x for x in (e.get("ok_http") or []) if isinstance(x, int)]
        thr = "HTTP 200-399%s PASS; other 4xx WARN; 5xx or no answer FAIL" % (" or %s" % ok if ok else "")
        hs = num(e.get("http_status"))
        if e.get("http_error"):
            add(name + ".http", url, role, "FAIL", "no HTTP answer: %s" % e["http_error"], thr, imp)
        elif hs is None:
            add(name + ".http", url, role, "UNKNOWN", "no HTTP status recorded", thr, imp)
        else:
            status = "PASS" if (200 <= hs <= 399 or hs in ok) else ("FAIL" if hs >= 500 or hs < 200 else "WARN")
            add(name + ".http", url, role, status, "HTTP %d in %s ms" % (hs, e.get("http_ms")), thr, imp)

    worst = max((c["status"] for c in checks), key=lambda s: SEVERITY[s]) if checks else "UNKNOWN"
    if meta is None or now is None:
        add("snapshot.meta", "snapshot", "other", "UNKNOWN", "meta.json missing or without collected_at", "file present")
        worst = max(worst, "UNKNOWN", key=lambda s: SEVERITY[s])
    counts = {s: sum(1 for c in checks if c["status"] == s) for s in ("PASS", "WARN", "FAIL", "UNKNOWN")}
    return {"tool": "dep_probe", "tool_version": VERSION, "collected_at": now, "overall": worst,
            "exit_code": EXIT[worst], "counts": counts, "thresholds": th, "checks": checks}


def render(res):
    out = ["dep_probe %s  snapshot time %s  OVERALL %s  (%s)" % (
        res["tool_version"],
        time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(res["collected_at"])) if res["collected_at"] else "unknown",
        res["overall"], ", ".join("%d %s" % (res["counts"][s], s) for s in ("PASS", "WARN", "FAIL", "UNKNOWN")))]
    for c in res["checks"]:
        out.append("[%-7s] %-20s %s" % (c["status"], c["id"], c["detail"]))
        if c["status"] != "PASS":
            out.append("            dependency: %s" % c["dependency"])
            out.append("            threshold:  %s" % c["threshold"])
            out.append("            if down:    %s" % c["impact"])
    out.append("")
    out.append("What breaks if a dependency is down:")
    seen = []
    for c in res["checks"]:
        if (c["role"], c["impact"]) not in seen:
            seen.append((c["role"], c["impact"]))
            out.append("  %-10s %s" % (c["role"], c["impact"]))
    return "\n".join(out) + "\n"


def cmd_audit(a):
    th = dict(THRESHOLDS)
    if a.thresholds:
        th.update(json.load(open(a.thresholds)))
    res = audit(a.dir, th)
    out = a.out or a.dir
    os.makedirs(out, exist_ok=True)
    write(os.path.join(out, "result.json"), json.dumps(res, indent=1, sort_keys=True) + "\n")
    txt = render(res)
    write(os.path.join(out, "result.txt"), txt)
    sys.stdout.write(txt)
    return res["exit_code"]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="cmd")
    c = sub.add_parser("collect")
    c.add_argument("dir")
    c.add_argument("--vl-cmd", default=DEFAULT_VL_CMD, help="command that prints the validator_list_sites RPC answer")
    c.add_argument("--vl-sites-json", help="read the RPC answer from this file instead of running --vl-cmd")
    c.add_argument("--endpoints", help="JSON list of {name, role, url, ok_http?, impact?}; replaces the built-in list")
    c.add_argument("--root", default="", help="read resolver files below this folder (for tests)")
    u = sub.add_parser("audit")
    u.add_argument("dir")
    u.add_argument("--out")
    u.add_argument("--thresholds", help="JSON object overriding threshold values")
    a = p.parse_args(argv)
    if a.cmd == "collect":
        return cmd_collect(a)
    if a.cmd == "audit":
        return cmd_audit(a)
    p.print_help()
    return 64


if __name__ == "__main__":
    sys.exit(main())
