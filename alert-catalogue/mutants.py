#!/usr/bin/env python3
"""mutants.py - break alertcat.py in one place at a time and confirm selftest.py notices.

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
    ("lt fires at the threshold", "    return v < t", "    return v <= t"),
    ("gt fires at the threshold", "    return v > t", "    return v >= t"),
    ("eq inverted", "    return v == t", "    return v != t"),
    ("ne inverted", "    return v != t", "    return v == t"),
    ("not_in inverted", "    return v not in t", "    return v in t"),
    ("FIRING and OK swapped", '"FIRING" if OPS[r["op"]](v, r["threshold"]) else "OK"', '"OK" if OPS[r["op"]](v, r["threshold"]) else "FIRING"'),
    ("missing source reported OK", 'except Missing as e:\n                res["state"] = "UNKNOWN"', 'except Missing as e:\n                res["state"] = "OK"'),
    ("values that cannot be compared reported OK", 'except TypeError:\n                res["observed"] = None\n                res["state"] = "UNKNOWN"', 'except TypeError:\n                res["observed"] = None\n                res["state"] = "OK"'),
    ("disabled rules still evaluated", '        if not r.get("enabled", True):', '        if False:'),
    ("true accepted as a number in a snapshot", "    if isinstance(v, bool) or not isinstance(v, (int, float)):", "    if not isinstance(v, (int, float)):"),
    ("true accepted as a number in a threshold", "    return isinstance(v, (int, float)) and not isinstance(v, bool)", "    return isinstance(v, (int, float))"),
    ("text accepted where a flag is expected", "    if not isinstance(v, bool):\n        raise Missing(f\"{path}: not true/false\")", "    if v is None:\n        raise Missing(f\"{path}: not true/false\")"),
    ("number accepted where text is expected", "    if not isinstance(v, str):", "    if v is None:"),
    ("state duration read as milliseconds", "    return round(int(v) / 1e6, 1)", "    return round(int(v) / 1e3, 1)"),
    ("validated ledger always present", '    return isinstance(section(s, "server_info").get("validated_ledger"), dict)', '    return isinstance(section(s, "server_info"), dict)'),
    ("empty history counted as one range", '    if v.strip() == "empty":\n        return 0', '    if v.strip() == "empty":\n        return 1'),
    ("ranges split on the wrong character", 'len([p for p in v.split(",") if p.strip()])', 'len([p for p in v.split(";") if p.strip()])'),
    ("absent amendment_blocked read as blocked", '.get("amendment_blocked", False)', '.get("amendment_blocked", True)'),
    ("amendment_blocked text accepted", '        raise Missing("server_info.amendment_blocked: not true/false")', '        return False'),
    ("supported amendments counted", '        if e["supported"] is False and isinstance(c, int)', '        if e["supported"] is True and isinstance(c, int)'),
    ("majority needs one vote more", "isinstance(t, int) and c >= t:", "isinstance(t, int) and c > t:"),
    ("entry without `supported` skipped", "            raise Missing(\"feature.pending: an entry has no true/false `supported`\")", "            continue"),
    ("days left counted in hours", "    return round((exp - now).total_seconds() / 86400, 2)", "    return round((exp - now).total_seconds() / 3600, 2)"),
    ("quorum excess adds instead of subtracts", 'num(s, "server_info.validation_quorum") - num(s, "validators.trusted_count")', 'num(s, "server_info.validation_quorum") + num(s, "validators.trusted_count")'),
    ("own vote never counted", '    own = 1 if text(s, "server_info.server_state") == "proposing" else 0', '    own = 0 if text(s, "server_info.server_state") == "proposing" else 0'),
    ("own vote always counted", '    own = 1 if text(s, "server_info.server_state") == "proposing" else 0', '    own = 1 if text(s, "server_info.server_state") == "proposing" else 1'),
    ("agreement is the missed share", "    return round(100 * (1 - missed / total), 4)", "    return round(100 * (missed / total), 4)"),
    ("24h rule reads the 1h window", '    return _agreement(s, "24h")', '    return _agreement(s, "1h")'),
    ("percent not scaled", "    return round(100 * part / whole, 2)", "    return round(part / whole, 2)"),
    ("memory rule reads free swap", 'num(s, "host.mem.MemAvailable_kB"), num(s, "host.mem.MemTotal_kB")', 'num(s, "host.mem.SwapFree_kB"), num(s, "host.mem.MemTotal_kB")'),
    ("swap rule reports free instead of used", '    return _pct(total - free, total, "host.mem swap")', '    return _pct(free, total, "host.mem swap")'),
    ("no swap is UNKNOWN instead of 0", "    if total == 0:\n        return 0.0", "    if total == -1:\n        return 0.0"),
    ("exit 0 while firing", '    if summary["firing"] > 0:\n        return 1', '    if summary["firing"] > 0:\n        return 0'),
    ("exit 0 while unknown", '    if summary["unknown"] > 0:\n        return 3', '    if summary["unknown"] > 0:\n        return 0'),
    ("any override key accepted", "            if k not in OVERRIDE_KEYS:", "            if False:"),
    ("overrides not applied", "            by_id[rid][k] = v", "            pass"),
    ("override threshold type not checked", '            if k == "threshold":\n                check_threshold', '            if k == "nothing":\n                check_threshold'),
    ("duplicate rule ids accepted", "        if rid in seen:\n            raise BadInput", "        if False:\n            raise BadInput"),
    ("unknown severity accepted in rules", '        if r["severity"] not in SEVERITIES:', "        if False:"),
    ("empty first_steps accepted", '        if not isinstance(r["first_steps"], list) or not r["first_steps"]:', '        if not isinstance(r["first_steps"], list):'),
    ("replay passes when only one set matches", 'sorted(s["firing_ids"]) == want_f and sorted(s["unknown_ids"]) == want_u', 'sorted(s["firing_ids"]) == want_f or sorted(s["unknown_ids"]) == want_u'),
    ("replay ignores the unknown set", 'sorted(s["firing_ids"]) == want_f and sorted(s["unknown_ids"]) == want_u', 'sorted(s["firing_ids"]) == want_f'),
    ("replay coverage never lacking", '        lacking = [k for k in need if seen[r["id"]][k] < 1]', '        lacking = [k for k in need if seen[r["id"]][k] < 0]'),
    ("replay coverage skips boundary cases", '(["boundary"] if r["op"] in NUMERIC_OPS else [])', '([])'),
    ("one healthy snapshot is enough", "    ok = len(healthy) >= 2 and", "    ok = len(healthy) >= 1 and"),
    ("render --check always matches", "        same = on_disk == textout", "        same = True"),
    ("any method can be requested", "    if method not in READ_ONLY:", "    if False:"),
    ("host id copied into the snapshot", '        si = pick(info, ("build_version", "server_state",', '        si = pick(info, ("hostid", "build_version", "server_state",'),
    ("node key copied into the snapshot", '        si["pubkey_validator_set"] = info.get("pubkey_validator") not in (None, "", "none")', '        si["pubkey_validator_set"] = info.get("pubkey_validator")'),
    ("`none` read as a key being set", 'not in (None, "", "none")', 'not in (None, "")'),
    ("full feature id kept", '                row = {"id": fid[:12]}', '                row = {"id": fid}'),
    ("enabled amendments listed as pending", '            if isinstance(e, dict) and e.get("enabled") is False:', '            if isinstance(e, dict):'),
    ("trusted validators counted from the wrong list", 'snap["validators"] = {"trusted_count": len(val["trusted_validator_keys"]),', 'snap["validators"] = {"trusted_count": len(val["publisher_lists"]),'),
    ("VHS address built without the key", 'vhs = http_json(f"{a.vhs.rstrip(\'/\')}/v1/network/validator/{key}")', 'vhs = http_json(f"{a.vhs.rstrip(\'/\')}/v1/network/validator/")'),
    ("failed sources not recorded", '            errors[method] = type(e).__name__ if not isinstance(e, BadInput) else "response not readable"', '            pass'),
    ("MemAvailable taken from MemFree", '        if name in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree"):', '        if name in ("MemTotal", "MemFree", "SwapTotal", "SwapFree"):'),
    ("free disk space is the total", '"free_bytes": st.f_bavail * st.f_frsize}', '"free_bytes": 2 * st.f_blocks * st.f_frsize}'),
    ("result omits the snapshot hash", '"snapshot_sha256": sha256_file(a.snapshot)', '"snapshot_sha256": sha256_file(a.rules)'),
    ("report sorts OK first", 'order = {"FIRING": 0, "UNKNOWN": 1, "OK": 2, "DISABLED": 3}', 'order = {"FIRING": 2, "UNKNOWN": 1, "OK": 0, "DISABLED": 3}'),
    ("summary counts unknown as ok", '"unknown": count["UNKNOWN"], "disabled"', '"unknown": 0, "disabled"'),
]


def main():
    with open(os.path.join(HERE, "alertcat.py"), encoding="utf-8") as f:
        source = f.read()
    tmp = tempfile.mkdtemp(prefix="alertcat-mutants-")
    killed = crashed = survived = notfound = 0
    only = []
    try:
        work = os.path.join(tmp, "copy")
        shutil.copytree(HERE, work, ignore=shutil.ignore_patterns("sample-run", "__pycache__"))
        p = subprocess.run([sys.executable, os.path.join(work, "selftest.py")], capture_output=True, text=True)
        print(f"baseline (no change): exit={p.returncode} {p.stdout.strip().splitlines()[-1] if p.stdout.strip() else ''}")
        if p.returncode != 0:
            print("the unchanged self-test must pass first")
            return 1
        only = [int(x) for x in sys.argv[1:]]
        for i, (name, old, new) in enumerate(MUTANTS, 1):
            if only and i not in only:
                continue
            if source.count(old) != 1:
                notfound += 1
                print(f"M{i:02d} NOT FOUND ({source.count(old)} matches): {name}")
                continue
            with open(os.path.join(work, "alertcat.py"), "w", encoding="utf-8") as f:
                f.write(source.replace(old, new))
            p = subprocess.run([sys.executable, os.path.join(work, "selftest.py")], capture_output=True, text=True)
            fails = [line for line in p.stdout.splitlines() if line.startswith("FAIL")]
            if "Traceback" in p.stdout + p.stderr:
                crashed += 1
                print(f"M{i:02d} KILLED BY A CRASH: {name}")
            elif p.returncode == 1 and fails:
                killed += 1
                print(f"M{i:02d} killed ({len(fails)} failed checks, first: {fails[0][5:75]}): {name}")
            else:
                survived += 1
                print(f"M{i:02d} SURVIVED: {name}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"MUTANTS total={len(MUTANTS)} killed={killed} by_crash={crashed} survived={survived} not_found={notfound}")
    if only:
        print(f"(only {len(only)} of the mutants were run)")
        return 0 if killed == len(only) else 1
    return 0 if killed == len(MUTANTS) else 1


if __name__ == "__main__":
    sys.exit(main())
