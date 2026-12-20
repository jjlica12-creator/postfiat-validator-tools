#!/usr/bin/env python3
"""mutants.py - break clocksync.py in one place at a time and confirm selftest.py notices.

Each mutant is one text replacement in a temporary copy of this folder. A mutant counts as
killed only when the self-test exits 1 with at least one FAIL line and no Python traceback,
that is, through a failed check and not through a crash. Exits 1 if any mutant survives, is
killed by a crash, or its text is not found exactly once.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))

MUTANTS = [
    ("ge fires only above the value", "        return v >= t", "        return v > t"),
    ("le fires only below the value", "        return v <= t", "        return v < t"),
    ("eq inverted", "        return v == t\n    return v in t", "        return v != t\n    return v in t"),
    ("in inverted", "    return v in t\n", "    return v not in t\n"),
    ("warn checked before fail", 'for level, state in (("fail", "FAIL"), ("warn", "WARN")):\n            c = r.get(level)', 'for level, state in (("warn", "WARN"), ("fail", "FAIL")):\n            c = r.get(level)'),
    ("missing value graded OK", 'res["state"], res["reason"], res["observed"] = "UNKNOWN", str(e), None', 'res["state"], res["reason"], res["observed"] = "OK", str(e), None'),
    ("not collected graded UNKNOWN", 'res["state"], res["reason"] = "N/A", str(e)', 'res["state"], res["reason"] = "UNKNOWN", str(e)'),
    ("not collected graded OK", 'res["state"], res["reason"] = "N/A", str(e)', 'res["state"], res["reason"] = "OK", str(e)'),
    ("requires ignored", '        if r.get("requires"):\n            need(s, r["requires"])', '        if False:\n            need(s, r["requires"])'),
    ("error inside a collected part ignored", '    if part.get("error"):\n        raise Missing', '    if False:\n        raise Missing'),
    ("missing `available` read as collected", '    if not isinstance(part, dict) or not isinstance(part.get("available"), bool):', '    if not isinstance(part, dict):'),
    ("true accepted as a number", "    return isinstance(v, (int, float)) and not isinstance(v, bool)", "    return isinstance(v, (int, float))"),
    ("stopped services counted", '    return len([x for x in v if isinstance(x, dict) and x.get("active") is True])', "    return len([x for x in v if isinstance(x, dict)])"),
    ("kernel flag text accepted", '    if not isinstance(v, bool):\n        raise Missing("host.kernel.unsync: not true/false")', '    if v is None:\n        raise Missing("host.kernel.unsync: not true/false")'),
    ("maxerror read as milliseconds", '    return round(num(s, "host.kernel.maxerror_us") / 1000, 3)', '    return round(num(s, "host.kernel.maxerror_us"), 3)'),
    ("any leap text accepted", "    if v not in LEAP_VALUES:", "    if False:"),
    ("offset sign kept", '    return round(abs(num(s, "host.chrony.tracking.system_offset_s")) * 1000, 6)', '    return round(num(s, "host.chrony.tracking.system_offset_s") * 1000, 6)'),
    ("offset left in seconds", '    return round(abs(num(s, "host.chrony.tracking.system_offset_s")) * 1000, 6)', '    return round(abs(num(s, "host.chrony.tracking.system_offset_s")), 6)'),
    ("root delay not halved", 'num(s, "host.chrony.tracking.root_delay_s") / 2 + num', 'num(s, "host.chrony.tracking.root_delay_s") + num'),
    ("root dispersion left out", ' / 2 + num(s, "host.chrony.tracking.root_dispersion_s")) * 1000, 6)', ' / 2 + 0 * num(s, "host.chrony.tracking.root_dispersion_s")) * 1000, 6)'),
    ("reference age measured backwards", '    return round(num(s, "collected_epoch") - num(s, "host.chrony.tracking.ref_time_epoch"), 1)', '    return round(num(s, "host.chrony.tracking.ref_time_epoch") - num(s, "collected_epoch"), 1)'),
    ("unreachable sources counted", '        if x["reach"] > 0:', '        if x["reach"] >= 0:'),
    ("only fully reachable sources counted", '        if x["reach"] > 0:', '        if x["reach"] == 255:'),
    ("source row without reach skipped", '            raise Missing("host.chrony.sources: a row has no numeric `reach`")', "            continue"),
    ("stratum 0 read as best", "    return 16 if v == 0 else v", "    return v"),
    ("slow call compared anyway", "    if trip < 0 or trip > limit:", "    if trip < 0:"),
    ("node time compared with the send time", "    return round(abs(node - (sent + got) / 2) * 1000, 1)", "    return round(abs(node - sent) * 1000, 1)"),
    ("node clock difference signed", "    return round(abs(node - (sent + got) / 2) * 1000, 1)", "    return round((node - (sent + got) / 2) * 1000, 1)"),
    ("month name not checked", "    if not m or m.group(2) not in MONTHS:", "    if not m:"),
    ("fraction of the node time dropped", "+ float(m.group(7) or 0)", "+ 0 * float(m.group(7) or 0)"),
    ("unsigned offset not converted", "    if v >= 2 ** 31:\n        v -= 2 ** 32", "    if False:\n        v -= 2 ** 32"),
    ("close offset sign kept", "        v -= 2 ** 32\n    return abs(v)", "        v -= 2 ** 32\n    return v"),
    ("close offset text accepted", '        raise Missing("node.server_info.close_time_offset: not a whole number")', "        return 0"),
    ("newest ledger is the first row", '    return max(v, key=lambda x: x["seq"])', "    return v[0]"),
    ("oldest ledger used", '    return max(v, key=lambda x: x["seq"])', '    return min(v, key=lambda x: x["seq"])'),
    ("ripple epoch left out of ahead", '    return round(_newest(s)["close_time"] + RIPPLE_EPOCH - num(s, "node.newest_read_epoch"), 1)', '    return round(_newest(s)["close_time"] - num(s, "node.newest_read_epoch"), 1)'),
    ("lag has the sign of ahead", '    return round(num(s, "node.newest_read_epoch") - (_newest(s)["close_time"] + RIPPLE_EPOCH), 1)', '    return round((_newest(s)["close_time"] + RIPPLE_EPOCH) - num(s, "node.newest_read_epoch"), 1)'),
    ("any close flag counted", '    return round(100 * len([x for x in v if x["close_flags"] & 1]) / len(v), 2)', '    return round(100 * len([x for x in v if x["close_flags"]]) / len(v), 2)'),
    ("flag compared instead of masked", '    return round(100 * len([x for x in v if x["close_flags"] & 1]) / len(v), 2)', '    return round(100 * len([x for x in v if x["close_flags"] == 1]) / len(v), 2)'),
    ("share not in percent", '    return round(100 * len([x for x in v if x["close_flags"] & 1]) / len(v), 2)', '    return round(len([x for x in v if x["close_flags"] & 1]) / len(v), 2)'),
    ("too few ledgers graded anyway", "    if len(v) < least:", "    if False:"),
    ("exit 0 on FAIL", '        code, worst = 2, "FAIL"', '        code, worst = 0, "FAIL"'),
    ("exit 0 on WARN", '        code, worst = 1, "WARN"', '        code, worst = 0, "WARN"'),
    ("exit 0 on UNKNOWN", '        code, worst = 3, "UNKNOWN"', '        code, worst = 0, "UNKNOWN"'),
    ("WARN outranks FAIL", '    if count["FAIL"]:\n        code, worst = 2, "FAIL"\n    elif count["WARN"]:', '    if count["FAIL"] and not count["WARN"]:\n        code, worst = 2, "FAIL"\n    elif count["WARN"]:'),
    ("UNKNOWN row never offered", '        hit = bool(w.get("any_unknown")) and "UNKNOWN" in st.values()', '        hit = False'),
    ("all_ok ignored", '        if hit and all(st[rid] in ("OK", "N/A") for rid in w.get("all_ok", [])):', "        if hit:"),
    ("all_ok does not accept N/A", '        if hit and all(st[rid] in ("OK", "N/A") for rid in w.get("all_ok", [])):', '        if hit and all(st[rid] == "OK" for rid in w.get("all_ok", [])):'),
    ("decision needs every listed rule", '        hit = hit or any(st[a["rule"]] in a["states"] for a in w.get("any", []))', '        hit = hit or all(st[a["rule"]] in a["states"] for a in w.get("any", []))'),
    ("changing commands allowed among read-only checks", "            if m:\n                raise BadInput(f\"decision {did}: read_only_checks", "            if False:\n                raise BadInput(f\"decision {did}: read_only_checks"),
    ("operator label dropped from the runbook", '            dec.extend(f"- {OPERATOR_LABEL}{x}" for x in d["operator_decisions"])', '            dec.extend(f"- {x}" for x in d["operator_decisions"])'),
    ("operator label dropped from grade output", '            out.append(f"  OPERATOR DECISION, NOT DONE HERE: {step}")', '            out.append(f"  read-only check: {step}")'),
    ("duplicate rule ids accepted", "        if rid in seen:\n            raise BadInput", "        if False:\n            raise BadInput"),
    ("op not validated", '    else:\n        raise BadInput(f"{rid}.{level}: unknown op `{op}`")', '    else:\n        pass'),
    ("uncovered levels not reported", "            if r.get(level) is not None and (r[\"id\"], state) not in have:", "            if False:"),
    ("config may change any key", '            if k not in ("warn", "fail"):', "            if False:"),
    ("config replaces the op", '            by_id[rid][k] = {"op": by_id[rid][k]["op"], "value": v}', '            by_id[rid][k] = {"op": "le", "value": v}'),
    ("services not deduplicated", '        if kv.get("Id") and kv["Id"] not in seen and kv.get("LoadState") == "loaded":', '        if kv.get("Id") and kv.get("LoadState") == "loaded":'),
    ("services that are not installed listed", '        if kv.get("Id") and kv["Id"] not in seen and kv.get("LoadState") == "loaded":', '        if kv.get("Id") and kv["Id"] not in seen:'),
    ("unsync read from the wrong bit", "STA_UNSYNC = 0x0040", "STA_UNSYNC = 0x0001"),
    ("reach read as decimal", '"reach": int(f[5], 8)', '"reach": int(f[5])'),
    ("source offset from the wrong column", '"offset_s": float(f[8]), "error_s": float(f[9])', '"offset_s": float(f[7]), "error_s": float(f[9])'),
    ("tracking offset from the wrong column", '"system_offset_s": float(f[4]), "last_offset_s": float(f[5])', '"system_offset_s": float(f[5]), "last_offset_s": float(f[4])'),
    ("root dispersion from the wrong column", '"root_dispersion_s": float(f[11])', '"root_dispersion_s": float(f[10])'),
    ("tracking field count not checked", "    if len(f) != 14:", "    if len(f) < 3:"),
    ("missing chronyc reported as collected", '        host["chrony"] = {"available": False, "reason": "chronyc is not installed"}', '        host["chrony"] = {"available": True}'),
    ("failed chronyc reported as not installed", '            ch["error"] = str(e)[:200]', '            ch["available"] = False'),
    ("failed RPC reported as not asked", '        node["error"] = f"{type(e).__name__}: {e}"[:200]', '        node["available"] = False'),
    ("close offset taken from the top level", '        if "close_time_offset" in vl:\n            keep["close_time_offset"] = vl["close_time_offset"]', '        if "close_time_offset" in info:\n            keep["close_time_offset"] = info["close_time_offset"]'),
    ("whole server_info kept", '        keep = {k: info[k] for k in ("time", "build_version", "server_state") if k in info}', "        keep = dict(info)"),
    ("one ledger too few", '        for seq in range(newest["seq"] - 1, newest["seq"] - ledgers, -1):', '        for seq in range(newest["seq"] - 1, newest["seq"] - ledgers + 1, -1):'),
    ("RPC parameter list not checked", "    if method not in RPC_ALLOWED or set(params) - RPC_ALLOWED[method]:\n        raise BadInput(f\"refusing", "    if method not in RPC_ALLOWED:\n        raise BadInput(f\"refusing"),
    ("replay ignores decisions", ' and res["decisions"] == c.get("decisions", []) and', " and"),
    ("replay ignores the exit code", ' and res["summary"]["exit_code"] == c["exit"]', ""),
    ("replay ignores states", '        ok = got == want and', "        ok = True and"),
    ("coverage never asks for the exact value", '            if c["value"] not in obs:', "            if False:"),
    ("coverage never asks for the safe side", "            if not near:", "            if False:"),
    ("coverage never asks for UNKNOWN", '        want = ["OK", "UNKNOWN"] + ', '        want = ["OK"] + '),
]


def main():
    with open(os.path.join(HERE, "clocksync.py")) as f:
        src = f.read()
    bad = 0
    tmp = tempfile.mkdtemp(prefix="clocksync-mutants-")
    try:
        work = os.path.join(tmp, "w")
        shutil.copytree(HERE, work, ignore=shutil.ignore_patterns("sample-run", "__pycache__", "run-*"))
        base = subprocess.run([sys.executable, "selftest.py"], cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
        print(f"unchanged copy: self-test exit {base.returncode}, {base.stdout.strip().splitlines()[-1]}")
        if base.returncode != 0:
            return 1
        for i, (name, old, new) in enumerate(MUTANTS, 1):
            if src.count(old) != 1:
                print(f"M{i:02d} NOT FOUND ({src.count(old)} matches): {name}")
                bad += 1
                continue
            with open(os.path.join(work, "clocksync.py"), "w") as f:
                f.write(src.replace(old, new))
            p = subprocess.run([sys.executable, "selftest.py"], cwd=work, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True, timeout=120)
            fails = [ln for ln in p.stdout.splitlines() if ln.startswith("FAIL ")]
            crash = "Traceback" in p.stdout
            if p.returncode == 1 and fails and not crash:
                print(f"M{i:02d} killed by {len(fails)} failed check(s): {name}  [first: {fails[0][5:95]}]")
            elif crash:
                print(f"M{i:02d} KILLED BY A CRASH, not by a check: {name}")
                bad += 1
            else:
                print(f"M{i:02d} SURVIVED: {name}")
                bad += 1
    finally:
        shutil.rmtree(tmp)
    print(f"TOTAL mutants={len(MUTANTS)} killed_by_checks={len(MUTANTS) - bad} not_killed={bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
