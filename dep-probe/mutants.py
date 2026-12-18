#!/usr/bin/env python3
"""Mutation test: break one rule of dep_probe.py at a time and show that selftest.py fails.

Each mutant is one exact text replacement in a temporary copy of the tool.
A mutant is KILLED when selftest exits non-zero; the failing case lines are printed
so it is visible that an assertion (not a crash) caught it.
Exit 0 only if every mutant is killed and the unmodified tool passes.
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, "dep_probe.py")).read()

MUTANTS = [
    ("M01 missing value grades PASS", '    if value is None:\n        return "UNKNOWN"\n    if value >= fail:', '    if value is None:\n        return "PASS"\n    if value >= fail:'),
    ("M02 FAIL boundary off by one", "    if value >= fail:", "    if value > fail:"),
    ("M03 WARN boundary off by one", "    if value >= warn:", "    if value > warn:"),
    ("M04 cert FAIL boundary off by one", 'days <= th["cert_fail_days"]', 'days < th["cert_fail_days"]'),
    ("M05 cert WARN boundary off by one", 'days <= th["cert_warn_days"]', 'days < th["cert_warn_days"]'),
    ("M06 bad refresh status accepted", 'if st not in th["vl_refresh_ok_status"]:', "if False:"),
    ("M07 stale-refresh WARN limit 3 -> 4", '"vl_refresh_age_warn_intervals": 3,', '"vl_refresh_age_warn_intervals": 4,'),
    ("M08 leap status ignored", 'if leap != "Normal":', "if False:"),
    ("M09 old clock update ignored", 'age >= th["clock_ref_age_warn_s"]', "False"),
    ("M10 reach 0 counted as reachable", "if int(r[4], 8) != 0]", "if True]"),
    ("M11 stub-only resolver not UNKNOWN", 'only_stub = bool(ns) and all("loopback" in n for n in ns)', "only_stub = False"),
    ("M12 HTTP 5xx only a WARN", "hs >= 500 or hs < 200", "hs >= 600 or hs < 200"),
    ("M13 ok_http allowance ignored", "200 <= hs <= 399 or hs in ok", "200 <= hs <= 399"),
    ("M14 UNKNOWN outranks FAIL", '"UNKNOWN": 2, "FAIL": 3}', '"UNKNOWN": 3, "FAIL": 2}'),
    ("M15 connect error ignored", 'if e.get("connect_error"):', "if False:"),
    ("M16 DNS error ignored", 'if e.get("dns_error"):', "if False:"),
    ("M17 rejected certificate not FAIL", 'if "CERTIFICATE_VERIFY_FAILED" in cerr or "CertificateError" in cerr:', "if False:"),
    ("M18 redaction switched off", "                    out.append(self.tag(core))", "                    out.append(tok)"),
    ("M19 missing meta not reported", "    if meta is None or now is None:", "    if False:"),
    ("M20 missing cert date grades PASS", '                add(name + ".cert", url, role, "UNKNOWN", "no certificate end date recorded", thr, imp)', '                add(name + ".cert", url, role, "PASS", "no certificate end date recorded", thr, imp)'),
]


def selftest(tool):
    p = subprocess.run([sys.executable, os.path.join(HERE, "selftest.py"), tool],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
    return p.returncode, p.stdout


def main():
    rc, out = selftest(os.path.join(HERE, "dep_probe.py"))
    print("unmodified tool: selftest exit=%d  %s" % (rc, out.strip().splitlines()[-1]))
    bad = 0 if rc == 0 else 1
    with tempfile.TemporaryDirectory(prefix="depprobe-mut-") as d:
        for name, old, new in MUTANTS:
            if SRC.count(old) != 1:
                print("%-40s NOT APPLIED (pattern found %d times)" % (name, SRC.count(old)))
                bad += 1
                continue
            tool = os.path.join(d, "dep_probe.py")
            with open(tool, "w") as f:
                f.write(SRC.replace(old, new))
            rc, out = selftest(tool)
            failing = [l.split()[1] for l in out.splitlines() if l.startswith("FAIL ")]
            crashes = sum(1 for l in out.splitlines() if "CRASH" in l or "Traceback" in l)
            killed = rc != 0 and failing and crashes == 0
            print("%-40s %s exit=%d failing=%d crashes=%d: %s" % (
                name, "KILLED" if killed else "SURVIVED", rc, len(failing), crashes, ", ".join(failing[:4]) + (" ..." if len(failing) > 4 else "")))
            bad += 0 if killed else 1
    print("mutants: %d, not killed by an assertion: %d -> %s" % (len(MUTANTS), bad, "OK" if bad == 0 else "FAILED"))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
