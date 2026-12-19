#!/usr/bin/env python3
"""Mutation test: break one rule of netstack_audit.py at a time and show that selftest.py fails.

Each mutant is one exact text replacement in a temporary copy of the tool. A mutant is KILLED
when selftest exits non-zero; the first failing assertion is printed, so it is visible that an
assertion (not a crash) caught it. Exit 0 only if every mutant is killed and the unmodified
tool passes.
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, "netstack_audit.py")).read()

MUTANTS = [
    ("M01 missing value grades PASS", '    if value is None:\n        return "UNKNOWN"\n    if value > fail:', '    if value is None:\n        return "PASS"\n    if value > fail:'),
    ("M02 FAIL limit off by one", "    if value > fail:", "    if value >= fail:"),
    ("M03 WARN limit off by one", "    if value > warn:", "    if value >= warn:"),
    ("M04 minimum-setting FAIL limit off by one", "    if value < fail:", "    if value <= fail:"),
    ("M05 minimum-setting WARN limit off by one", "    if value < warn:", "    if value <= warn:"),
    ("M06 backwards counter counted as zero", "    if a is None or b is None or b < a:\n        return None\n    return b - a", "    if a is None or b is None:\n        return None\n    return max(b - a, 0)"),
    ("M07 UNKNOWN outranks FAIL", 'RANK = {"PASS": 0, "WARN": 1, "UNKNOWN": 2, "FAIL": 3}', 'RANK = {"PASS": 0, "WARN": 1, "UNKNOWN": 3, "FAIL": 2}'),
    ("M08 retransmit rate over received segments", '        out = self.counter(self.sn, "Tcp", "OutSegs")', '        out = self.counter(self.sn, "Tcp", "InSegs")'),
    ("M09 few-segment retransmissions graded as a rate", "        elif d_out < minseg:\n            g, d = \"WARN\"", "        elif False:\n            g, d = \"WARN\""),
    ("M10 since-boot retransmits use the interval", "        pb = pct(ret[1], out[1])", "        pb = pct(d_ret, d_out)"),
    ("M11 per-minute rate not scaled by the interval", "    return count * 60.0 / seconds", "    return count * 1.0"),
    ("M12 listen check reads overflows only", "        rate = None if (went_back(*ov) or went_back(*dr)) else per_min(d_dr, self.secs)", "        rate = None if (went_back(*ov) or went_back(*dr)) else per_min(d_ov and 0, self.secs)"),
    ("M13 listen backwards counter ignored", "        rate = None if (went_back(*ov) or went_back(*dr)) else per_min(d_dr, self.secs)", "        rate = per_min(d_dr, self.secs)"),
    ("M14 since-boot listen rate per second", "    return count * 86400.0 / seconds", "    return count * 1.0 / seconds"),
    ("M15 TCPRcvQDrop left out of queue drops", 'QUEUE_DROP_COUNTERS = ["TCPBacklogDrop", "TCPRcvQDrop", "RcvPruned", "TCPReqQFullDrop"]', 'QUEUE_DROP_COUNTERS = ["TCPBacklogDrop", "RcvPruned", "TCPReqQFullDrop"]'),
    ("M16 absent counter makes the sum UNKNOWN", "        if back or seen == 0:\n            return None, missing, back", "        if back or missing:\n            return None, missing, back"),
    ("M17 backwards counter in a sum ignored", "            if went_back(a, b):\n                back = True", "            if False:\n                back = True"),
    ("M18 abort on memory only a WARN", '            g, d, v = "FAIL", "%d connections aborted', '            g, d, v = "WARN", "%d connections aborted'),
    ("M19 memory-pressure events ignored", "        elif d_pr > 0:", "        elif False:"),
    ("M20 tcp mem compared with the high value", "        p = pct(tcp.get(\"mem\"), pressure)", "        p = pct(tcp.get(\"mem\"), high)"),
    ("M21 softnet columns read as decimal", "        rows = [[int(x, 16) for x in r] for r in rows]", "        rows = [[int(x, 10) for x in r] for r in rows]"),
    ("M22 softnet dropped reads the squeeze column", '                "dropped": sum(r[1] for r in rows),', '                "dropped": sum(r[2] for r in rows),'),
    ("M23 softnet uses the first CPU only", '                "time_squeeze": sum(r[2] for r in rows)}', '                "time_squeeze": rows[0][2]}'),
    ("M24 conntrack uses the second sample only", "        count = None if c1 is None or c2 is None else max(c1, c2)", "        count = None if c1 is None or c2 is None else c2"),
    ("M25 missing conntrack skipped even when required", '        if p is None and not self.cfg["conntrack_required"]:', "        if p is None:"),
    ("M26 SYN cookies off accepted", "        elif v == 0:\n            g, d = \"WARN\", \"SYN cookies are off", "        elif False:\n            g, d = \"WARN\", \"SYN cookies are off"),
    ("M27 interface down accepted", 'g = "UNKNOWN" if st is None else ("PASS" if st == "up" else "FAIL")', 'g = "UNKNOWN" if st is None else "PASS"'),
    ("M28 interface drops not graded", "                g = ge if RANK[ge] >= RANK[gd] else gd\n                v = max(pct(d_er, d_pk), pct(d_dp, d_pk))", "                g = ge\n                v = max(pct(d_er, d_pk), pct(d_dp, d_pk))"),
    ("M29 few-packet drops pass", '                g, v = "WARN", None\n', '                g, v = "PASS", None\n'),
    ("M30 single backwards interface counter hidden", "            elif any(went_back(sa.get(k), sb.get(k)) for k in NIC_GRADED_COUNTERS):", "            elif went_back(*pk) or went_back(*er) or went_back(*dp):"),
    ("M31 tx errors not counted", 'er = (tot(sa, ["rx_errors", "tx_errors"]), tot(sb, ["rx_errors", "tx_errors"]))', 'er = (tot(sa, ["rx_errors"]), tot(sb, ["rx_errors"]))'),
    ("M32 ignored interface still graded", "            if name in ignore:\n                continue", "            if False:\n                continue"),
    ("M33 nothing to grade passes silently", "        if graded == 0:", "        if False:"),
    ("M34 reboot between samples not noticed", "            same_boot = self.up[1] >= self.up[0]", "            same_boot = True"),
    ("M35 interval tolerance ignored", "        elif off > tol:", "        elif False:"),
    ("M36 new interface graded without a first sample", "            if a is None:\n                g, d, v = \"UNKNOWN\", \"interface was not there", "            if False:\n                g, d, v = \"UNKNOWN\", \"interface was not there"),
    ("M37 interface names not aliased", '            out[n] = "veth#%d" % nv', "            out[n] = n"),
    ("M38 unreadable file read as empty text", "    except OSError:\n        return None\n\n\ndef alias_names", "    except OSError:\n        return \"\"\n\n\ndef alias_names"),
    ("M39 orphans compared with a fixed 1000", "        p = pct(tcp.get(\"orphan\"), mo)", "        p = pct(tcp.get(\"orphan\"), 1000)"),
    ("M41 idle host with retransmissions passes", "        elif d_out < minseg and d_ret == 0:", "        elif d_out < minseg:"),
    ("M42 drops without packets are UNKNOWN", "                elif pk[1] == 0 and er[1] is not None and dp[1] is not None:", "                elif False:"),
    ("M43 coverage check never warns", "        elif share < minshare:", "        elif False:"),
    ("M44 coverage ignores the extra namespaces", "        segs = [self.tcp_segs_delta] + [o.tcp_segs_delta for o in others]", "        segs = [self.tcp_segs_delta]"),
    ("M45 coverage counts virtual interfaces", 'if r.get("kind") == "physical"]', "if True]"),
    ("M46 coverage judged on tiny traffic", "        elif pk < minpk:", "        elif pk < 1:"),
    ("M47 namespace graded on the host counters", "            s1 = dict((h1.get(\"netns\") or {}).get(label) or {}, monotonic_s", "            s1 = dict(h1, monotonic_s"),
    ("M48 namespace settings fall back to the host", "                self.sysctl[k] = ((snap.get(\"netns_sysctl\") or {}).get(label) or {}).get(k)", "                pass"),
    ("M49 namespace check ids not prefixed", '        self.checks.append({"id": self.prefix + cid,', '        self.checks.append({"id": cid,'),
    ("M50 PID written to the snapshot", '        s["netns"][label] = {k: read_text', '        s["netns"]["%s-%s" % (label, pid)] = {k: read_text'),
    ("M51 namespace files read from the host path", 'os.path.join(root, "proc", str(pid), "net", k)', 'os.path.join(root, "proc", "net", k)'),
    ("M52 TCP memory graded again per namespace", "        if self.label is not None:\n            return       # TCP memory", "        if False:\n            return       # TCP memory"),
    ("M40 exit code of UNKNOWN is 0", 'EXIT = {"PASS": 0, "WARN": 1, "FAIL": 2, "UNKNOWN": 3}', 'EXIT = {"PASS": 0, "WARN": 1, "FAIL": 2, "UNKNOWN": 0}'),
]


def run(tooldir):
    env = dict(os.environ, NETSTACK_TOOL_DIR=tooldir, PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run([sys.executable, os.path.join(HERE, "selftest.py")], capture_output=True, text=True, env=env)
    lines = (p.stdout + p.stderr).splitlines()
    first = next((l for l in lines if l.startswith("FAILED ASSERTION")), None)
    return p.returncode, first, lines[-1] if lines else ""


def main():
    code, _, last = run(HERE)
    print("unmodified tool: exit %d | %s" % (code, last))
    if code != 0:
        return 1
    killed = survived = by_crash = 0
    for name, old, new in MUTANTS:
        if SRC.count(old) != 1:
            print("NOT APPLIED %s (text found %d times)" % (name, SRC.count(old)))
            survived += 1
            continue
        with tempfile.TemporaryDirectory() as td:
            with open(os.path.join(td, "netstack_audit.py"), "w") as f:
                f.write(SRC.replace(old, new))
            code, first, last = run(td)
        if code != 0 and first:
            killed += 1
            print("KILLED   %s | %s" % (name, first[:150]))
        elif code != 0:
            killed += 1
            by_crash += 1
            print("KILLED   %s | by a crash, not an assertion: %s" % (name, last[:120]))
        else:
            survived += 1
            print("SURVIVED %s" % name)
    print("mutants: %d killed (%d of them by a crash), %d survived, of %d" % (killed, by_crash, survived, len(MUTANTS)))
    return 0 if survived == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
