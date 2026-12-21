#!/usr/bin/env python3
"""Mutation check for the self-test. Each entry changes one comparison, limit, constant
or guard in a copy of this folder; the self-test must then fail. A mutant that only
makes the tool crash is reported separately (the self-test counts an internal error as
its own failed check). Hand-picked mutants, one at a time, in a temporary folder that
is removed afterwards. Usage: mutants.py [--list-only] [ID ...]"""
import os
import shutil
import signal
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
T = "nunl.py"
QR = 'return max(math.ceil(f32(effective * f32(0.67))), math.ceil(f32(unl * f32(0.6))))'
CHANGES = [
    ("FLAG_INTERVAL = 256  #", "FLAG_INTERVAL = 255  #"),
    ('B58 = "rpshnaf39wBUDNEGHJKLM4PQRST7VWXYZ2bcdeCg65jkm8oFqi1tuvAxyz"', 'B58 = "rpshnaf39wBUDNEGHJKLM4PQRST7VWXYZ2bcdeCg65jkm8oFqi1tvuAxyz"'),
    ("NODE_PUBLIC = 0x1C", "NODE_PUBLIC = 0x1D"),
    ('hashlib.sha512(b"\\x00N")', 'hashlib.sha512(b"\\x00n")'),
    (QR, QR.replace("f32(0.67)", "f32(0.8)")),
    (QR, QR.replace("f32(0.6))", "f32(0.5))")),
    (QR, QR.replace("return max(", "return min(")),
    (QR, "return max(math.ceil(effective * 0.67), math.ceil(unl * 0.6))"),
    (QR, QR.replace("math.ceil(f32(effective", "math.floor(f32(effective")),
    (QR, QR.replace("f32(unl * f32(0.6))", "f32(effective * f32(0.6))")),
    ("return math.ceil(unl * 0.25)", "return math.floor(unl * 0.25)"),
    ("return math.ceil(unl * 0.25)", "return math.ceil(unl * 0.2)"),
    ("if len(raw) != 38 or raw[0] != NODE_PUBLIC:", "if len(raw) != 38:"),
    ("digest()[:4] != raw[34:]:\n        raise BadInput", "digest()[:4] != raw[34:] and False:\n        raise BadInput"),
    ("if not isinstance(text, str) or not text or any(c not in B58 for c in text):", "if not isinstance(text, str) or not text:"),
    ('re.fullmatch(r"(ED|02|03)[0-9A-F]{64}", text.upper())', 're.fullmatch(r"(ED|02|03|04)[0-9A-F]{64}", text.upper())'),
    ('re.fullmatch(r"(ED|02|03)[0-9A-F]{64}", text.upper())', 're.match(r"(ED|02|03)[0-9A-F]{64}", text.upper())'),
    ('re.fullmatch(r"(ED|02|03)[0-9A-F]{64}", text.upper())', 're.fullmatch(r"(ED|02|03)[0-9A-F]{64}", text)'),
    ('return "k_" + hashlib.sha256(key).hexdigest()[:12]', 'return "k_" + hashlib.sha256(key).hexdigest()[:11]'),
    ("if isinstance(value, bool) or not isinstance(value, int) or value < least:", "if not isinstance(value, int) or value < least:"),
    ("if isinstance(value, bool) or not isinstance(value, int) or value < least:", "if isinstance(value, bool) or not isinstance(value, int):"),
    ("if isinstance(value, bool) or not isinstance(value, int) or value < least:", "if isinstance(value, bool) or not isinstance(value, int) or value <= least:"),
    ('"trusted": sorted(key_id(b58_decode_node_public(k)) for k in trusted),', '"trusted": [key_id(b58_decode_node_public(k)) for k in trusted],'),
    ('for k in val.get("NegativeUNL", [])),', 'for k in val.get("negative_unl", [])),'),
    ('"lists": {"threshold": vlist.get("validator_list_threshold", 1),', '"lists": {"threshold": vlist.get("validator_list_threshold", 2),'),
    ('if res.get("error") == "entryNotFound":', 'if res.get("error"):'),
    ('res["node"].get("LedgerEntryType") == "NegativeUNL":', 'res["node"].get("LedgerEntryType"):'),
    ('"to_disable": key_id(hex_key(node["ValidatorToDisable"])) if "ValidatorToDisable" in node else None,',
     '"to_disable": key_id(hex_key(node["ValidatorToDisable"])) if "ValidatorToReEnable" in node else None,'),
    ('"to_reenable": key_id(hex_key(node["ValidatorToReEnable"])) if "ValidatorToReEnable" in node else None,',
     '"to_reenable": None,'),
    ('if isinstance(ledger, dict) and "close_time" in ledger:', 'if isinstance(ledger, dict):'),
    ("own = own_key if own_key else info.get(\"pubkey_validator\")", "own = info.get(\"pubkey_validator\") or own_key"),
    ('if own and own != "none":', "if own:"),
    ("            if sign == own:\n                own = master", "            if sign == own:\n                own = sign"),
    ('bundle.get("format") != "nunl-bundle-1":', 'bundle.get("format") is None:'),
    ('seq = whole(bundle.get("validated_seq"), "validated_seq", 1)', 'seq = whole(bundle.get("validated_seq"), "validated_seq", 0)'),
    ("        if len(set(keys)) != len(keys):", "        if False:"),
    ('    if not bundle["trusted"]:', "    if False:"),
    ('or any(not isinstance(a, bool) for a in lists["available"])):', 'or False):'),
    ('whole(lists.get("threshold"), "lists.threshold", 1)', 'whole(lists.get("threshold"), "lists.threshold", 0)'),
    ('if lists["available"] and lists["threshold"] > len(lists["available"]):', 'if lists["available"] and lists["threshold"] >= len(lists["available"]):'),
    ('if lists["available"] and lists["threshold"] > len(lists["available"]):', 'if lists["threshold"] > len(lists["available"]):'),
    ("if own is not None and not (isinstance(own, str) and KEY_ID.match(own)):", "if False:"),
    ('        if not re.fullmatch(r"[1-9]\\d*", key):', '        if not re.fullmatch(r"\\d+", key):'),
    ("        if int(key) > seq:", "        if int(key) >= seq:"),
    ("    if any(later < earlier for earlier, later in zip(times, times[1:])):", "    if any(later <= earlier for earlier, later in zip(times, times[1:])):"),
    ("    times = [headers[k] for k in sorted(headers, key=int)]", "    times = [headers[k] for k in sorted(headers)]"),
    ("        if first % FLAG_INTERVAL:", "        if False:"),
    ("        if first > seq:", "        if first >= seq:"),
    ('        if entry["key"] in seen:', "        if False:"),
    ('    if obj.get("to_disable") is not None and obj["to_disable"] in seen:', "    if False:"),
    ('    if obj.get("to_reenable") is not None and obj["to_reenable"] not in seen:', "    if False:"),
    ("    if seconds < 3600:", "    if seconds <= 3600:"),
    ("    if seconds < 172800:", "    if seconds < 86400:"),
    ("    oldest = min(int(k) for k in headers)", "    oldest = max(int(k) for k in headers if int(k) != seq) if len(headers) > 1 else seq"),
    ("    if oldest == seq:\n        return None", "    if oldest == seq:\n        return 3, 1"),
    ("    return int(math.floor(ledgers * pace[0] / pace[1] + 0.5))", "    return int(math.floor(ledgers * pace[0] / pace[1]))"),
    ("    return int(math.floor(ledgers * pace[0] / pace[1] + 0.5))", "    return int(round(ledgers * pace[0] / pace[1]))"),
    ("    next_flag = (seq // FLAG_INTERVAL + 1) * FLAG_INTERVAL", "    next_flag = -(-seq // FLAG_INTERVAL) * FLAG_INTERVAL"),
    ('    listed = len(trusted & set(disabled))', '    listed = len(disabled)'),
    ('    effective = unl - len(trusted & set(bundle["negative_rpc"]))', '    effective = unl - len(bundle["negative_rpc"])'),
    ('    effective = unl - len(trusted & set(bundle["negative_rpc"]))', '    effective = unl - len(trusted & set(disabled))'),
    ('    if set(bundle["negative_rpc"]) == set(disabled):', '    if len(bundle["negative_rpc"]) == len(disabled):'),
    ('        if str(first) in headers and str(seq) in headers:', '        if False:'),
    ('"flag_periods": ledgers // FLAG_INTERVAL,', '"flag_periods": -(-ledgers // FLAG_INTERVAL),'),
    ("        if key not in trusted:\n            off_unl.append(key)", "        if key in trusted:\n            off_unl.append(key)"),
    ('    for key, first in sorted(disabled.items(), key=lambda kv: (kv[1], kv[0])):', '    for key, first in sorted(disabled.items(), key=lambda kv: (-kv[1], kv[0])):'),
    ('        rules.append(["disabled", "WARN", text])', '        rules.append(["disabled", "OK", text])'),
    ('        rules.append(["pending", "WARN", text])', '        rules.append(["pending", "OK", text])'),
    ("    if to_disable:\n        text = ", "    if to_disable and not to_reenable:\n        text = "),
    ("    elif to_reenable:\n        rules.append([\"pending\", \"OK\"", "    elif to_reenable:\n        rules.append([\"pending\", \"WARN\""),
    ('    if listed >= fig["max_listed"]:', '    if listed > fig["max_listed"]:'),
    ('    unavailable = lists["available"].count(False)', '    unavailable = lists["available"].count(True)'),
    ('threshold = min(lists["threshold"], len(lists["available"]) - lists["threshold"] + 1)', 'threshold = lists["threshold"]'),
    ('threshold = min(lists["threshold"], len(lists["available"]) - lists["threshold"] + 1)', 'threshold = min(lists["threshold"], len(lists["available"]) - lists["threshold"])'),
    ("    if threshold is not None and unavailable >= threshold:", "    if threshold is not None and unavailable > threshold:"),
    ('"quorum_without_negative_unl": quorum_rule(unl, unl)})', '"quorum_without_negative_unl": quorum_rule(unl, effective)})'),
    ('fig["quorum_expected"], fig["margin"] = expected, effective - reported', 'fig["quorum_expected"], fig["margin"] = expected, unl - reported'),
    ('        if reported != bundle["validators_quorum"]:', "        if False:"),
    ("        elif reported > effective:", "        elif reported >= effective:"),
    ("        elif reported > effective:", "        elif False:"),
    ("        elif reported != expected:", "        elif reported < expected:"),
    ("        elif reported != expected:", "        elif reported > expected:"),
    ("    elif own == to_reenable:", "    elif False:"),
    ("    elif own in disabled:\n        rules.append([\"own_key\", \"FAIL\"", "    elif own in disabled:\n        rules.append([\"own_key\", \"WARN\""),
    ("    elif own == to_disable:\n        rules.append([\"own_key\", \"FAIL\"", "    elif own == to_disable:\n        rules.append([\"own_key\", \"WARN\""),
    ("    elif own == to_disable:", "    elif False:"),
    ("    elif own not in trusted:", "    elif own in trusted:"),
    ("    overall = max((r[1] for r in rules), key=GRADES.index)", "    overall = min((r[1] for r in rules), key=GRADES.index)"),
    ("    for n in range(max_listed(unl) + 1):", "    for n in range(max_listed(unl)):"),
    ('        rows.append("%8d  %8d  %6d  %d" % (n, unl - n, q, unl - n - q))', '        rows.append("%8d  %8d  %6d  %d" % (n, unl - n, q, unl - q))'),
    ('        got = lines[ref["line"] - 1] if 0 < ref["line"] <= len(lines) else ""', '        got = lines[ref["line"]] if 0 < ref["line"] < len(lines) else ""'),
    ('        if ref["expect"] not in got:', '        if ref["expect"] not in "\\n".join(lines):'),
    ('        return GRADES.index(result["overall"])', "        return 0"),
    ("            return 1 if problems else 0", "            return 0"),
    ("            if args.unl_size < 1:", "            if args.unl_size < 0:"),
]
MUTANTS = [("M%02d" % (i + 1), T, old, new) for i, (old, new) in enumerate(CHANGES)]
TMP = None


def cleanup():
    if TMP and os.path.isdir(TMP) and os.path.basename(TMP).startswith("nunl-mutants-"):
        shutil.rmtree(TMP, ignore_errors=True)


def on_signal(signum, _frame):
    cleanup()
    sys.exit(128 + signum)


def main():
    global TMP
    args = sys.argv[1:]
    list_only = "--list-only" in args
    wanted = {a for a in args if a != "--list-only"}
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, on_signal)
    TMP = tempfile.mkdtemp(prefix="nunl-mutants-")
    parent = os.getppid()
    killed = crashed = survived = notfound = 0
    try:
        for mid, name, old, new in MUTANTS:
            if wanted and mid not in wanted:
                continue
            if os.getppid() != parent:  # the session that started this run is gone
                break
            with open(os.path.join(HERE, name), encoding="utf-8") as handle:
                text = handle.read()
            if text.count(old) != 1 or old == new:
                notfound += 1
                print("%s NOT FOUND (%d matches) in %s: %s" % (mid, text.count(old), name, old.strip()[:60]), flush=True)
                continue
            if list_only:
                continue
            work = os.path.join(TMP, mid)
            shutil.copytree(HERE, work, ignore=shutil.ignore_patterns("sample-run", "run-*", "__pycache__"))
            with open(os.path.join(work, name), "w", encoding="utf-8") as handle:
                handle.write(text.replace(old, new))
            proc = subprocess.run([sys.executable, os.path.join(work, "selftest.py"), "--quiet"],
                                  capture_output=True, text=True, timeout=300)
            failed = [ln for ln in proc.stdout.split("\n") if ln.startswith("FAILED ")]
            only_crash = bool(failed) and all("internal error" in ln for ln in failed)
            if proc.returncode == 0:
                survived += 1
                verdict = "SURVIVED"
            elif only_crash or not failed:
                crashed += 1
                verdict = "KILLED-BY-CRASH"
            else:
                killed += 1
                verdict = "KILLED"
            print("%s %-15s %s -> %s | failed checks: %d | first: %s" % (
                mid, verdict, " ".join(old.split())[:58], " ".join(new.split())[:58], len(failed),
                failed[0][7:130] if failed else "-"), flush=True)
            shutil.rmtree(work, ignore_errors=True)
    finally:
        cleanup()
    total = killed + crashed + survived + notfound
    if list_only:
        print("mutants: %d listed, %d not found exactly once" % (len(MUTANTS), notfound))
        return 1 if notfound else 0
    print("mutants: %d run, %d killed by a failed check, %d killed only by a crash, %d survived, %d not found"
          % (total, killed, crashed, survived, notfound))
    return 0 if survived == 0 and notfound == 0 and crashed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
