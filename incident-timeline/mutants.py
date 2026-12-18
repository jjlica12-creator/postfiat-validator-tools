#!/usr/bin/env python3
"""Mutation check: each mutant breaks one rule of incident_timeline.py.
The self-test must pass on the original and fail on every mutant.

Usage: python3 mutants.py      (exit 0 when all mutants are caught)
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "incident_timeline.py")
TEST = os.path.join(HERE, "selftest.py")

MUTANTS = [
    ("M01 clock-step threshold raised to 10 s", 'STEP_MIN_S = 0.1 ', 'STEP_MIN_S = 10.0 '),
    ("M02 StartedAt tolerance made huge", 'CONSISTENT_S = 5.0 ', 'CONSISTENT_S = 1e12 '),
    ("M03 crash host_down labelled MEASURED",
     '(no clean stop line: upper bound)", "UPPER_BOUND")', '(no clean stop line: upper bound)", "MEASURED")'),
    ("M04 crash classified as clean", 'kind = "crash_reboot"', 'kind = "clean_reboot"'),
    ("M05 clock correction applied to the wrong side", 'if s["after_us"] > us)', 'if s["after_us"] < us)'),
    ("M06 in-boot gaps use the wall clock",
     'return meas(dur(a["mono_us"], b["mono_us"]), label + " (monotonic clock)")',
     'return meas(dur(a["t_us"], b["t_us"]), label + " (monotonic clock)")'),
    ("M07 first monitor check may predate the container start",
     'first(events, "monitor_check", nb, after=cstart["t_us"])', 'first(events, "monitor_check", nb)'),
    ("M08 IPv4 addresses not redacted", 'text = IP4.sub("<ip>", text)', 'pass'),
    ("M09 hostname not redacted", 'text = text.replace(hostname, "<host>")', 'pass'),
    ("M10 any container's lines accepted",
     'cid = re.escape(container_id) if container_id else r"[0-9a-f]{64}"', 'cid = r"[0-9a-f]{64}"'),
    ("M11 UNKNOWN part summed as zero",
     'return unk("at least one part is UNKNOWN")', 'return meas(0.0, "sum")'),
    ("M12 stale journal file kept after a failed collect",
     '            if os.path.exists(p):\n                os.remove(p)', '            pass'),
    ("M13 build exits 0 on UNKNOWN", 'return 3 if res["classification"] == "UNKNOWN" else 0', 'return 0'),
    ("M14 systemd/sudo lines count as monitoring",
     'if kind == "monitor_check" and ident in ("systemd", "sudo", "kernel"):', 'if False:'),
    ("M15 last entry of a boot tracked wrongly", 'if rt >= b["last_us"]:', 'if rt <= b["last_us"]:'),
    ("M16 clock-step sign flipped",
     'delta = (off - b["_prev"][0]) / 1e6', 'delta = (b["_prev"][0] - off) / 1e6'),
    ("M17 kernel boot line not tied to its boot",
     'kboot = first(events, "kernel_boot", nb)', 'kboot = first(events, "kernel_boot")'),
    ("M18 byte-list messages dropped", 'return bytes(v).decode("utf-8", "replace")', 'return ""'),
    ("M19 docker zero time parsed as a real time", 'if y < 1970:', 'if y < 0:'),
    ("M20 'shutdown' command not recognised", r'|/shutdown\b', ''),
    ("M21 unparsed journal lines not counted", 'bad += 1\n            continue\n        try:\n            mono',
     'bad += 0\n            continue\n        try:\n            mono'),
    ("M22 missing container stop line treated as measured",
     '(no container stop line: upper bound)", "UPPER_BOUND"', '(no container stop line: upper bound)", "MEASURED"'),
    ("M23 container never restarted reported as zero",
     'm["container_not_running"] = unk("no container start line in the new boot")',
     'm["container_not_running"] = meas(0.0, "none")'),
    ("M24 container id kept in full", 'text = HEX64.sub(lambda m: m.group(0)[:12], text)', 'pass'),
]


def selftest(tool):
    p = subprocess.run([sys.executable, TEST, tool], capture_output=True, text=True)
    fails = [l for l in p.stdout.splitlines() if l.startswith("FAIL")]
    return p.returncode, fails, p.stderr.strip().splitlines()[-1:] if p.stderr.strip() else []


def main():
    src = open(SRC).read()
    rc, fails, _ = selftest(SRC)
    print("original: selftest exit %d, %d failing checks" % (rc, len(fails)))
    if rc != 0:
        return 1
    tmp = tempfile.mkdtemp(prefix="incident-timeline-mutants-")
    survived = 0
    try:
        for name, old, new in MUTANTS:
            if src.count(old) != 1:
                print("%s: BAD MUTANT (pattern found %d times)" % (name, src.count(old)))
                survived += 1
                continue
            path = os.path.join(tmp, "incident_timeline.py")
            with open(path, "w") as f:
                f.write(src.replace(old, new))
            rc, fails, err = selftest(path)
            caught = rc != 0
            survived += 0 if caught else 1
            how = (fails[0][5:60] if fails else ("crash: " + (err[0][:60] if err else "?")))
            print("%s: %s (exit %d, %d failing checks; first: %s)"
                  % (name, "caught" if caught else "SURVIVED", rc, len(fails), how))
    finally:
        shutil.rmtree(tmp)
    print("mutants: %d, caught %d, survived %d" % (len(MUTANTS), len(MUTANTS) - survived, survived))
    return 1 if survived else 0


if __name__ == "__main__":
    sys.exit(main())
