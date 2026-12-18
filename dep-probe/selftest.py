#!/usr/bin/env python3
"""Self-test for dep_probe.py on fixture snapshots built at test time.

Every case states the expected exit code and the expected status of EVERY check
(base map + the overrides shown on its line). An exception inside a case is a
reported case failure, not a crash. Exit 0 only if all cases pass.
Usage: python3 selftest.py [path/to/dep_probe.py]
"""
import copy
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "dep_probe.py")
spec = importlib.util.spec_from_file_location("dep_probe_under_test", TOOL)
dp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dp)

NOW = 1800000000  # snapshot time used by every fixture
DAY = 86400


def vl_time(epoch):
    return time.strftime("%Y-%b-%d %H:%M:%S", time.gmtime(epoch)) + ".000000000 UTC"


def ref_time(epoch):
    return time.strftime("%a %b %d %H:%M:%S %Y", time.gmtime(epoch))


def ep(name, role, url, **kw):
    https = url.startswith("https")
    e = {"name": name, "role": role, "url": url, "ok_http": [], "https": https,
         "dns_ms": 4.0, "dns_error": None, "addresses": ["<ip:public#1>"],
         "tcp_ms": 20.0, "tls_ms": 40.0 if https else None, "connect_error": None,
         "tls_version": "TLSv1.3" if https else None,
         "cert_not_after": "fixture" if https else None,
         "cert_not_after_epoch": NOW + 60 * DAY if https else None,
         "http_status": 200, "http_ms": 30.0, "http_error": None}
    e.update(kw)
    return e


def base():
    """A healthy snapshot as a dict: file name -> text (None = file absent)."""
    tracking = ("Reference ID    : <refid> (<ip:link-local#1>)\nStratum         : 4\n"
                "Ref time (UTC)  : %s\nSystem time     : 0.000012000 seconds fast of NTP time\n"
                "Leap status     : Normal\n" % ref_time(NOW - 10))
    sources = ("MS Name/IP address         Stratum Poll Reach LastRx Last sample\n"
               "===============================================================================\n"
               "^* <ip:link-local#1>             3   4   377     5    +25us[  +28us] +/-  375us\n"
               "^- <ip:public#2>                 2  10   377   742  -2085us[-2169us] +/-   12ms\n"
               "^? <ip:public#3>                 2   6     0    8d   +271ms[ +262us] +/- 8224us\n")
    return {
        "meta.json": {"tool": "dep_probe", "tool_version": dp.VERSION, "collected_at": NOW, "notes": []},
        "vl_sites.json": {"validator_sites": [{"uri": "https://vl.example.org/vl.json", "last_refresh_status": "accepted",
                                               "last_refresh_time": vl_time(NOW - 120), "refresh_interval_min": 5}]},
        "resolv_stub.txt": "nameserver <ip:loopback#1>\noptions edns0\n",
        "resolv_upstream.txt": "nameserver <ip:private#2>\nnameserver <ip:private#3>\n",
        "chrony_tracking.txt": tracking,
        "chrony_sources.txt": sources,
        "endpoints.json": {"endpoints": [
            ep("unl_site_1", "unl_site", "https://vl.example.org/vl.json"),
            ep("public_rpc", "public_rpc", "https://rpc.example.org/", http_status=400, ok_http=[400]),
            ep("plain", "other", "http://plain.example.org/"),
        ]},
    }


BASE_MAP = {"vl1.refresh": "PASS", "dns.resolvers": "PASS", "time.sync": "PASS", "time.sources": "PASS",
            "unl_site_1.dns": "PASS", "unl_site_1.connect": "PASS", "unl_site_1.cert": "PASS", "unl_site_1.http": "PASS",
            "public_rpc.dns": "PASS", "public_rpc.connect": "PASS", "public_rpc.cert": "PASS", "public_rpc.http": "PASS",
            "plain.dns": "PASS", "plain.connect": "PASS", "plain.http": "PASS"}
U = "unl_site_1"


def write_snapshot(snap, d):
    for name, body in snap.items():
        if body is None:
            continue
        with open(os.path.join(d, name), "w") as f:
            f.write(body if isinstance(body, str) else json.dumps(body))


CASES = []


def case(name, expect_exit, overrides=None, full=None):
    """Decorator: the function edits a base snapshot dict in place."""
    def reg(fn):
        exp = dict(full) if full is not None else dict(BASE_MAP, **(overrides or {}))
        CASES.append((name, fn, expect_exit, exp))
        return fn
    return reg


def e0(s):
    return s["endpoints.json"]["endpoints"][0]


def site(s):
    return s["vl_sites.json"]["validator_sites"][0]


def track(s, old, new):
    assert old in s["chrony_tracking.txt"], old
    s["chrony_tracking.txt"] = s["chrony_tracking.txt"].replace(old, new)


@case("base_all_pass", 0)
def _(s): pass

# --- unreachable site
@case("unreachable_site_refused", 2, {U + ".connect": "FAIL", U + ".cert": "UNKNOWN", U + ".http": "UNKNOWN"})
def _(s): e0(s).update(tcp_ms=None, tls_ms=None, tls_version=None, cert_not_after=None, cert_not_after_epoch=None,
                       http_status=None, http_ms=None, connect_error="ConnectionRefusedError: [Errno 111] Connection refused")

@case("unreachable_site_dns_failure", 2, {U + ".dns": "FAIL", U + ".connect": "UNKNOWN", U + ".cert": "UNKNOWN", U + ".http": "UNKNOWN"})
def _(s): e0(s).update(dns_ms=None, addresses=None, tcp_ms=None, tls_ms=None, tls_version=None, cert_not_after=None,
                       cert_not_after_epoch=None, http_status=None, http_ms=None, dns_error="gaierror: [Errno -2] Name or service not known")

# --- certificate
@case("cert_expired_rejected_by_tls", 2, {U + ".connect": "FAIL", U + ".cert": "FAIL", U + ".http": "UNKNOWN"})
def _(s): e0(s).update(tls_ms=None, tls_version=None, cert_not_after=None, cert_not_after_epoch=None, http_status=None, http_ms=None,
                       connect_error="SSLCertVerificationError: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: certificate has expired")

@case("cert_end_date_in_the_past", 2, {U + ".cert": "FAIL"})
def _(s): e0(s)["cert_not_after_epoch"] = NOW - DAY

@case("cert_7_days_left_boundary_fail", 2, {U + ".cert": "FAIL"})
def _(s): e0(s)["cert_not_after_epoch"] = NOW + 7 * DAY

@case("cert_8_days_left_warn", 1, {U + ".cert": "WARN"})
def _(s): e0(s)["cert_not_after_epoch"] = NOW + 8 * DAY

@case("cert_21_days_left_boundary_warn", 1, {U + ".cert": "WARN"})
def _(s): e0(s)["cert_not_after_epoch"] = NOW + 21 * DAY

@case("cert_22_days_left_pass", 0)
def _(s): e0(s)["cert_not_after_epoch"] = NOW + 22 * DAY

@case("cert_end_date_missing_unknown", 3, {U + ".cert": "UNKNOWN"})
def _(s): e0(s)["cert_not_after_epoch"] = None

# --- validator-list refresh
@case("vl_refresh_14_min_pass", 0)
def _(s): site(s)["last_refresh_time"] = vl_time(NOW - 14 * 60)

@case("vl_refresh_stale_15_min_boundary_warn", 1, {"vl1.refresh": "WARN"})
def _(s): site(s)["last_refresh_time"] = vl_time(NOW - 15 * 60)

@case("vl_refresh_stale_59_min_warn", 1, {"vl1.refresh": "WARN"})
def _(s): site(s)["last_refresh_time"] = vl_time(NOW - 59 * 60)

@case("vl_refresh_stale_60_min_boundary_fail", 2, {"vl1.refresh": "FAIL"})
def _(s): site(s)["last_refresh_time"] = vl_time(NOW - 60 * 60)

@case("vl_refresh_status_same_sequence_pass", 0)
def _(s): site(s)["last_refresh_status"] = "same_sequence"

@case("vl_refresh_status_invalid_fail", 2, {"vl1.refresh": "FAIL"})
def _(s): site(s)["last_refresh_status"] = "invalid"

@case("vl_no_site_configured_fail", 2, full=dict({k: v for k, v in BASE_MAP.items() if k != "vl1.refresh"}, **{"vl.refresh": "FAIL"}))
def _(s): s["vl_sites.json"]["validator_sites"] = []

@case("vl_status_missing_unknown", 3, {"vl1.refresh": "UNKNOWN"})
def _(s): site(s)["last_refresh_status"] = None

@case("vl_refresh_time_garbled_unknown", 3, {"vl1.refresh": "UNKNOWN"})
def _(s): site(s)["last_refresh_time"] = "yesterday"

@case("vl_interval_zero_unknown", 3, {"vl1.refresh": "UNKNOWN"})
def _(s): site(s)["refresh_interval_min"] = 0

# --- clock
@case("clock_unsynchronised_fail", 2, {"time.sync": "FAIL"})
def _(s): track(s, "Leap status     : Normal", "Leap status     : Not synchronised")

@case("clock_offset_0.25s_warn", 1, {"time.sync": "WARN"})
def _(s): track(s, "0.000012000 seconds fast", "0.250000000 seconds slow")

@case("clock_offset_1.5s_fail", 2, {"time.sync": "FAIL"})
def _(s): track(s, "0.000012000 seconds fast", "1.500000000 seconds fast")

@case("clock_last_update_5000s_ago_warn", 1, {"time.sync": "WARN"})
def _(s): track(s, ref_time(NOW - 10), ref_time(NOW - 5000))

@case("clock_leap_line_missing_unknown", 3, {"time.sync": "UNKNOWN"})
def _(s): track(s, "Leap status     : Normal\n", "")

@case("clock_offset_line_missing_unknown", 3, {"time.sync": "UNKNOWN"})
def _(s): track(s, "System time     : 0.000012000 seconds fast of NTP time\n", "")

@case("time_one_reachable_source_warn", 1, {"time.sources": "WARN"})
def _(s): s["chrony_sources.txt"] = s["chrony_sources.txt"].replace("10   377   742", "10     0   742")

@case("time_no_reachable_source_fail", 2, {"time.sources": "FAIL"})
def _(s): s["chrony_sources.txt"] = s["chrony_sources.txt"].replace("   377  ", "     0  ")

@case("time_sources_garbled_unknown", 3, {"time.sources": "UNKNOWN"})
def _(s): s["chrony_sources.txt"] = "506 Cannot talk to daemon\n"

# --- DNS
@case("slow_dns_800ms_warn", 1, {U + ".dns": "WARN"})
def _(s): e0(s)["dns_ms"] = 800.0

@case("slow_dns_3000ms_boundary_fail", 2, {U + ".dns": "FAIL"})
def _(s): e0(s)["dns_ms"] = 3000.0

@case("dns_time_missing_unknown", 3, {U + ".dns": "UNKNOWN"})
def _(s): e0(s)["dns_ms"] = None

@case("one_resolver_warn", 1, {"dns.resolvers": "WARN"})
def _(s): s["resolv_upstream.txt"] = "nameserver <ip:private#2>\n"

@case("no_resolver_fail", 2, {"dns.resolvers": "FAIL"})
def _(s): s["resolv_upstream.txt"] = "options edns0\n"

@case("only_stub_resolver_known_unknown", 3, {"dns.resolvers": "UNKNOWN"})
def _(s): s["resolv_upstream.txt"] = None

@case("no_upstream_file_but_real_resolvers_in_stub_pass", 0)
def _(s):
    s["resolv_upstream.txt"] = None
    s["resolv_stub.txt"] = "nameserver <ip:private#2>\nnameserver <ip:public#3>\n"

# --- connect / http
@case("slow_connect_2000ms_warn", 1, {U + ".connect": "WARN"})
def _(s): e0(s).update(tcp_ms=900.0, tls_ms=1100.0)

@case("slow_connect_7000ms_fail", 2, {U + ".connect": "FAIL"})
def _(s): e0(s).update(tcp_ms=3000.0, tls_ms=4000.0)

@case("tls_time_missing_unknown", 3, {U + ".connect": "UNKNOWN"})
def _(s): e0(s)["tls_ms"] = None

@case("tcp_time_missing_unknown", 3, {"plain.connect": "UNKNOWN"})
def _(s): s["endpoints.json"]["endpoints"][2]["tcp_ms"] = None

@case("http_503_fail", 2, {U + ".http": "FAIL"})
def _(s): e0(s)["http_status"] = 503

@case("http_404_warn", 1, {U + ".http": "WARN"})
def _(s): e0(s)["http_status"] = 404

@case("http_400_without_allowance_warn", 1, {"public_rpc.http": "WARN"})
def _(s): s["endpoints.json"]["endpoints"][1]["ok_http"] = []

@case("http_no_answer_fail", 2, {U + ".http": "FAIL"})
def _(s): e0(s).update(http_status=None, http_ms=None, http_error="timeout: timed out")

@case("http_status_missing_unknown", 3, {U + ".http": "UNKNOWN"})
def _(s): e0(s)["http_status"] = None

# --- missing files: UNKNOWN, never PASS
@case("missing_file_vl_sites", 3, full=dict({k: v for k, v in BASE_MAP.items() if k != "vl1.refresh"}, **{"vl.refresh": "UNKNOWN"}))
def _(s): s["vl_sites.json"] = None

@case("missing_file_resolver_both", 3, {"dns.resolvers": "UNKNOWN"})
def _(s): s["resolv_upstream.txt"] = s["resolv_stub.txt"] = None

@case("missing_file_chrony_tracking", 3, {"time.sync": "UNKNOWN"})
def _(s): s["chrony_tracking.txt"] = None

@case("missing_file_chrony_sources", 3, {"time.sources": "UNKNOWN"})
def _(s): s["chrony_sources.txt"] = None

@case("missing_file_endpoints", 3, full={"vl1.refresh": "PASS", "dns.resolvers": "PASS", "time.sync": "PASS", "time.sources": "PASS", "endpoints": "UNKNOWN"})
def _(s): s["endpoints.json"] = None

@case("malformed_endpoints_json", 3, full={"vl1.refresh": "PASS", "dns.resolvers": "PASS", "time.sync": "PASS", "time.sources": "PASS", "endpoints": "UNKNOWN"})
def _(s): s["endpoints.json"] = "{not json"

@case("missing_file_meta", 3, dict({"vl1.refresh": "UNKNOWN", "time.sync": "UNKNOWN", U + ".cert": "UNKNOWN", "public_rpc.cert": "UNKNOWN", "snapshot.meta": "UNKNOWN"}))
def _(s): s["meta.json"] = None

@case("empty_snapshot_folder", 3, full={"vl.refresh": "UNKNOWN", "dns.resolvers": "UNKNOWN", "time.sync": "UNKNOWN", "time.sources": "UNKNOWN", "endpoints": "UNKNOWN", "snapshot.meta": "UNKNOWN"})
def _(s):
    for k in list(s):
        s[k] = None

# --- exit-code order
@case("order_fail_beats_unknown", 2, {U + ".http": "FAIL", "time.sources": "UNKNOWN"})
def _(s):
    e0(s)["http_status"] = 503
    s["chrony_sources.txt"] = None

@case("order_unknown_beats_warn", 3, {U + ".http": "WARN", "time.sources": "UNKNOWN"})
def _(s):
    e0(s)["http_status"] = 404
    s["chrony_sources.txt"] = None


def run_cases():
    fails = 0
    for name, fn, want_exit, want in CASES:
        d = tempfile.mkdtemp(prefix="depprobe-st-")
        try:
            snap = copy.deepcopy(base())
            fn(snap)
            write_snapshot(snap, d)
            res = dp.audit(d)
            got = {c["id"]: c["status"] for c in res["checks"]}
            nonpass = {k: v for k, v in sorted(got.items()) if v != "PASS"}
            ok = got == want and res["exit_code"] == want_exit
            if ok:
                print("PASS %-48s exit=%d non-PASS=%s; %d other checks PASS" % (name, res["exit_code"], json.dumps(nonpass, sort_keys=True), len(got) - len(nonpass)))
            else:
                fails += 1
                diff = {k: (want.get(k), got.get(k)) for k in sorted(set(want) | set(got)) if want.get(k) != got.get(k)}
                print("FAIL %-48s exit want=%d got=%d; (want, got) differences=%s" % (name, want_exit, res["exit_code"], diff))
        except Exception:
            fails += 1
            print("FAIL %-48s CRASH: %s" % (name, traceback.format_exc().strip().splitlines()[-1]))
        finally:
            shutil.rmtree(d, ignore_errors=True)
    return fails


def unit(name, cond, shown):
    print("%s %-48s %s" % ("PASS" if cond else "FAIL", name, shown))
    return 0 if cond else 1


def run_units():
    fails = 0
    try:
        r = dp.Redactor()
        a = r.line("nameserver 10.1.2.3")
        b = r.line("Ref time (UTC)  : Fri Dec 18 01:24:13 2026")
        c = r.line("peer [2001:db8::7]:2559 and 10.1.2.3 again, 203.0.113.9")
        fails += unit("redact_ipv4_replaced", a == "nameserver <ip:private#1>", repr(a))
        fails += unit("redact_clock_time_untouched", b == "Ref time (UTC)  : Fri Dec 18 01:24:13 2026", repr(b))
        fails += unit("redact_ipv6_and_same_address_same_tag", "2001:db8" not in c and "<ip:private#1>" in c and "10.1.2.3" not in c and "203.0.113.9" not in c, repr(c))
        t = r.text("System time     : 0.000012345 seconds fast\n")
        fails += unit("redact_decimal_number_untouched", t == "System time     : 0.000012345 seconds fast\n", repr(t))
    except Exception:
        fails += 1
        print("FAIL %-48s CRASH: %s" % ("redactor_units", traceback.format_exc().strip().splitlines()[-1]))
    # collect -> audit round trip without any network: a closed local port and a name that cannot resolve
    d = tempfile.mkdtemp(prefix="depprobe-st-")
    try:
        root = os.path.join(d, "root")
        os.makedirs(os.path.join(root, "etc"))
        with open(os.path.join(root, "etc", "resolv.conf"), "w") as f:
            f.write("# c\nnameserver 10.9.8.7\nnameserver 10.9.8.6\nsearch a.example b.example\n")
        vl = os.path.join(d, "vl.json")
        with open(vl, "w") as f:
            json.dump({"result": {"validator_sites": [{"uri": "file:///nowhere", "last_refresh_status": "accepted",
                       "last_refresh_time": vl_time(int(time.time()) - 60), "refresh_interval_min": 5}]}}, f)
        epf = os.path.join(d, "eps.json")
        with open(epf, "w") as f:
            json.dump([{"name": "closed", "role": "other", "url": "http://127.0.0.1:9/"},
                       {"name": "noname", "role": "other", "url": "https://no-such-host.invalid/"}], f)
        snap = os.path.join(d, "snap")
        import io, contextlib
        with contextlib.redirect_stdout(io.StringIO()):
            rc = dp.main(["collect", snap, "--vl-sites-json", vl, "--endpoints", epf, "--root", root])
        res = dp.audit(snap)
        got = {c["id"]: c["status"] for c in res["checks"]}
        stub = open(os.path.join(snap, "resolv_stub.txt")).read()
        allfiles = "".join(open(os.path.join(snap, n)).read() for n in os.listdir(snap))
        fails += unit("collect_closed_port_connect_fail", got.get("closed.connect") == "FAIL" and got.get("closed.http") == "UNKNOWN", "closed.connect=%s closed.http=%s" % (got.get("closed.connect"), got.get("closed.http")))
        fails += unit("collect_unresolvable_name_dns_fail", got.get("noname.dns") == "FAIL" and got.get("noname.cert") == "UNKNOWN", "noname.dns=%s noname.cert=%s" % (got.get("noname.dns"), got.get("noname.cert")))
        fails += unit("collect_vl_site_and_resolvers_graded", got.get("vl1.refresh") == "PASS" and got.get("dns.resolvers") == "PASS", "vl1.refresh=%s dns.resolvers=%s" % (got.get("vl1.refresh"), got.get("dns.resolvers")))
        fails += unit("collect_stores_no_address_literal", "10.9.8" not in allfiles and "127.0.0.1" not in allfiles.replace("http://127.0.0.1:9/", "") and "search <2 names>" in stub, repr(stub))
        fails += unit("collect_exit_0_audit_exit_2", rc == 0 and res["exit_code"] == 2, "collect rc=%d audit exit=%d" % (rc, res["exit_code"]))
    except Exception:
        fails += 1
        print("FAIL %-48s CRASH: %s" % ("collect_round_trip", traceback.format_exc().strip().splitlines()[-1]))
    finally:
        shutil.rmtree(d, ignore_errors=True)
    return fails


if __name__ == "__main__":
    f = run_cases() + run_units()
    total = len(CASES) + 9
    print("selftest: %d checks, %d failed, tool %s -> %s" % (total, f, dp.VERSION, "OK" if f == 0 else "FAILED"))
    sys.exit(0 if f == 0 else 1)
