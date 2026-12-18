#!/usr/bin/env python3
"""Mutation test: break one rule of fee_audit.py at a time and show that selftest.py fails.

Each mutant is one exact text replacement in a temporary copy of the tool.
A mutant is KILLED when selftest exits non-zero; the first failing assertion is printed
so it is visible that an assertion (not a crash) caught it.
Exit 0 only if every mutant is killed and the unmodified tool passes.
"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, "fee_audit.py")).read()

MUTANTS = [
    ("M01 missing value grades PASS", '    if value is None:\n        return "UNKNOWN"\n    if value > fail:', '    if value is None:\n        return "PASS"\n    if value > fail:'),
    ("M02 FAIL limit off by one", "    if value > fail:", "    if value >= fail:"),
    ("M03 WARN limit off by one", "    if value > warn:", "    if value >= warn:"),
    ("M04 wrong setting only a WARN", '            s, d = "FAIL", "the ledger\'s setting differs from the expected value"', '            s, d = "WARN", "the ledger\'s setting differs from the expected value"'),
    ("M05 expected value never compared", "        elif got != want:", "        elif False:"),
    ("M06 hex base fee read as decimal", "            return int(x.strip(), 16)", "            return int(x.strip(), 10)"),
    ("M07 XRP units scaled by 1e5", "    return int(round(f * 1000000))", "    return int(round(f * 100000))"),
    ("M08 UNKNOWN outranks FAIL", 'RANK = {"PASS": 0, "WARN": 1, "UNKNOWN": 2, "FAIL": 3}', 'RANK = {"PASS": 0, "WARN": 1, "UNKNOWN": 3, "FAIL": 2}'),
    ("M09 internal difference ignored", "            if val != ref:", "            if False:"),
    ("M10 same-ledger difference only a WARN", "    elif diffs and same_ledger:", "    elif False:"),
    ("M11 different-ledger difference a FAIL", '    same_ledger = v["fs_ledger_index"] is not None and v["fs_ledger_index"] == v["seq"]', "    same_ledger = True"),
    ("M12 fewer comparisons accepted", "    if compared < 7:", "    if compared < 3:"),
    ("M13 unvalidated FeeSettings accepted", '    elif v["fs_validated"] is not True:', "    elif False:"),
    ("M14 any object type taken as FeeSettings", '    if node.get("LedgerEntryType") == "FeeSettings":', "    if True:"),
    ("M15 newer ...Drops form not read", '        if "BaseFeeDrops" in node:', "        if False:"),
    ("M16 bad server state accepted", '    elif st not in th["ok_server_states"]:', "    elif False:"),
    ("M17 failed RPC calls not reported", '        add(name + ".rpc", "UNKNOWN" if failed else "PASS", {"failed_methods": failed},', '        add(name + ".rpc", "PASS", {"failed_methods": failed},'),
    ("M18 missing source graded like a present one", "    if not present:", "    if False:"),
    ("M19 sequence gap signed, not absolute", '        gap = abs(lv["seq"] - pv["seq"])', '        gap = lv["seq"] - pv["seq"]'),
    ("M20 differing views never FAIL", '    elif gap is not None and gap <= th["seq_gap_warn"]:', "    elif False:"),
    ("M21 far-apart views still FAIL", '    elif gap is not None and gap <= th["seq_gap_warn"]:', "    elif True:"),
    ("M22 view comparison skipped when equal test broken", "    elif lt == pt:", "    elif True:"),
    ("M23 network mismatch ignored (source)", '        elif got != exp["network_id"]:', "        elif False:"),
    ("M24 network mismatch ignored (views)", "    elif ln != pn:", "    elif False:"),
    ("M25 version difference ignored", "    elif lb != pb:", "    elif False:"),
    ("M26 one-sided escalation ignored", "    elif (lm > w) != (pm > w):", "    elif False:"),
    ("M27 queue fill computed as a fraction", '    v["queue_fill_pct"] = None if q is None else round(q * 100, 4)', '    v["queue_fill_pct"] = None if q is None else round(q, 4)'),
    ("M28 zero divisor not guarded", "    if a is None or b is None or b <= 0:", "    if a is None or b is None:"),
    ("M29 booleans counted as numbers", "def num(x):\n    \"\"\"Whole number from an int or a string of digits; anything else is None.\"\"\"\n    if isinstance(x, bool):\n        return None", "def num(x):\n    \"\"\"Whole number from an int or a string of digits; anything else is None.\"\"\"\n    if isinstance(x, bool):\n        return int(x)"),
    ("M30 any RPC method allowed", "    if method not in METHODS:", "    if False:"),
    ("M31 whitelist switched off", "    return keep(res, KEEP[method])", "    return res"),
    ("M32 transport error message kept", '            replies[m] = {"status": "error", "error": "transport: " + type(e).__name__}', '            replies[m] = {"status": "error", "error": "transport: " + str(e)}'),
    ("M33 open-ledger fee uses the minimum level", '    v["open_fee_multiple"] = ratio(v["open_ledger_level"], v["reference_level"])', '    v["open_fee_multiple"] = ratio(v["minimum_level"], v["reference_level"])'),
    ("M34 load ratio inverted", '    v["load_ratio"] = ratio(v["load_factor"], v["load_base"])', '    v["load_ratio"] = ratio(v["load_base"], v["load_factor"])'),
    ("M35 exit codes for WARN and FAIL swapped", 'EXIT = {"PASS": 0, "WARN": 1, "FAIL": 2, "UNKNOWN": 3}', 'EXIT = {"PASS": 0, "WARN": 2, "FAIL": 1, "UNKNOWN": 3}'),
    ("M36 configured expected value ignored", "                cfg[sec][k] = val", "                pass"),
]


def selftest(tool):
    p = subprocess.run([sys.executable, os.path.join(HERE, "selftest.py"), tool],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
    return p.returncode, p.stdout


def main():
    rc, out = selftest(os.path.join(HERE, "fee_audit.py"))
    print("unmodified tool: selftest exit=%d  %s" % (rc, out.strip().splitlines()[-1]))
    bad = 0 if rc == 0 else 1
    killed = 0
    with tempfile.TemporaryDirectory(prefix="feeaudit-mut-") as d:
        for name, old, new in MUTANTS:
            if SRC.count(old) != 1:
                print("%-46s NOT APPLIED (pattern found %d times)" % (name, SRC.count(old)))
                bad += 1
                continue
            tool = os.path.join(d, "fee_audit.py")
            with open(tool, "w") as f:
                f.write(SRC.replace(old, new))
            rc, out = selftest(tool)
            fails = [l for l in out.splitlines() if l.startswith("FAIL ")]
            if rc != 0 and fails:
                killed += 1
                print("%-46s KILLED   %d assertion(s) failed, first: %s" % (name, len(fails), fails[0][5:110]))
            elif rc != 0:
                bad += 1
                print("%-46s CRASHED  (selftest exit=%d without a failing assertion)" % (name, rc))
            else:
                bad += 1
                print("%-46s SURVIVED" % name)
    print("mutants: %d of %d killed, %d problem(s)" % (killed, len(MUTANTS), bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
