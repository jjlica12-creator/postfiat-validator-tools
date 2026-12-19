#!/usr/bin/env python3
"""mutants.py - break rpc_doctest.py in one place at a time and confirm selftest.py notices.

Each mutant is one text substitution in a copy of the tool. The self-test is run against the copy
in a temporary folder. A mutant is "killed by a failed check" when the self-test exits 1 with FAIL
lines and no traceback, "killed by a crash" when a traceback appears, and "survived" when the
self-test still passes. Exit 0 only if every mutant is killed by a failed check.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))

MUTANTS = [
    ("M01 integer no longer accepted where number is documented", 'return actual == "integer" and "number" in expected', "return False"),
    ("M02 only the first documented type is accepted", "if actual in expected:", "if actual == expected[0]:"),
    ("M03 true/false reported as integer", 'return "boolean"', 'return "integer"'),
    ("M04 optional flag ignored when a field is missing", 'elif missing and not field["optional"]:', "elif missing:"),
    ("M05 missing fields never reported", 'elif missing and not field["optional"]:', "elif False:"),
    ("M06 type mismatches never reported", 'if wrong:\n        status = "TYPE_MISMATCH"', 'if False:\n        status = "TYPE_MISMATCH"'),
    ("M07 empty array reported as missing", 'yield ("empty", None)', 'yield ("missing", None)'),
    ("M08 wrong container reported as missing", 'yield ("shape", json_type(value))', 'yield ("missing", None)'),
    ("M09 absent optional reported as OK", 'status = "ABSENT_OPTIONAL"', 'status = "OK"'),
    ("M10 unverifiable field reported as OK", 'status = "UNVERIFIED_EMPTY"', 'status = "OK"'),
    ("M11 [] in a path ignored", "depth += 1", "depth += 0"),
    ("M12 request parameters not checked against the list", "return method in READ_ONLY and params in READ_ONLY[method]", "return method in READ_ONLY"),
    ("M13 every method allowed", "return method in READ_ONLY and params in READ_ONLY[method]", "return True"),
    ("M14 send() does not re-check the list", 'if not request_allowed(call["method"], call["params"]):\n        raise', 'if False:\n        raise'),
    ("M15 duplicate rows accepted", 'if any(f["path"] == path for f in cur["fields"]):', "if False:"),
    ("M16 unknown type words accepted", "if not types or any(t not in JSON_TYPES for t in types):", "if not types:"),
    ("M17 ', optional' never sets the flag", "optional = True", "optional = False"),
    ("M18 paths outside result accepted", 'if not (path == "result" or path.startswith("result.")) or ".." in path or path.endswith("."):', "if False:"),
    ("M19 missing fields do not change the exit code", 'bad = totals["MISSING"] + totals["TYPE_MISMATCH"] + totals["calls_failed"]', 'bad = totals["TYPE_MISMATCH"] + totals["calls_failed"]'),
    ("M20 type mismatches do not change the exit code", 'bad = totals["MISSING"] + totals["TYPE_MISMATCH"] + totals["calls_failed"]', 'bad = totals["MISSING"] + totals["calls_failed"]'),
    ("M21 failed calls do not change the exit code", 'bad = totals["MISSING"] + totals["TYPE_MISMATCH"] + totals["calls_failed"]', 'bad = totals["MISSING"] + totals["TYPE_MISMATCH"]'),
    ("M22 strict mode does nothing", 'bad += totals["UNVERIFIED_EMPTY"]', "bad += 0"),
    ("M23 error responses checked as if they were good", 'result.get("status") != "success"', 'result.get("status") == "never"'),
    ("M24 IPv4 addresses not replaced", 's = IPV4.sub("IP-REDACTED", s)', "s = s"),
    ("M25 node keys in text not replaced", 's = NODE_KEY.sub("nREDACTED", s)', "s = s"),
    ("M26 IPv6 addresses not replaced", 'return IPV6.sub("[IP-REDACTED]", s)', "return s"),
    ("M27 named sensitive fields not replaced", 'hide = k in SENSITIVE_KEYS or (parent == "ports" and k in PORT_KEYS)', 'hide = parent == "ports" and k in PORT_KEYS'),
    ("M28 port list not replaced", 'hide = k in SENSITIVE_KEYS or (parent == "ports" and k in PORT_KEYS)', "hide = k in SENSITIVE_KEYS"),
    ("M29 key-shaped object keys not renamed", "if NODE_KEY.fullmatch(k):", "if False:"),
    ("M30 consensus peer ids not renamed", 'elif parent == "peer_positions":', "elif False:"),
    ("M31 samples saved without redaction", "text = dump_json(trim(redact(doc), limit, stats))", "text = dump_json(trim(doc, limit, stats))"),
    ("M32 trim keeps the first items instead of the ones with new fields", "if i == 0 or not sh <= seen:", "if True:"),
    ("M33 long arrays not trimmed", "if len(value) > limit:", "if False:"),
    ("M34 objects with ordinary keys trimmed too", "if len(keys) > limit and all(HASHLIKE.fullmatch(k) for k in keys):", "if len(keys) > limit:"),
    ("M35 * in the reference matches nothing but *", 'if xs != "*" and xs != ys:', "if xs != ys:"),
    ("M36 any key matches any key", 'if xs != "*" and xs != ys:', "if False:"),
    ("M37 path length not compared", "if len(a) != len(b):", "if False:"),
    ("M38 extra paths inverted", "return sorted(p for p in leaves if not any(path_matches(d, p) for d in documented))", "return sorted(p for p in leaves if any(path_matches(d, p) for d in documented))"),
    ("M39 volatile keys not shown as *", 'return "*" if HASHLIKE.fullmatch(seg) else seg', "return seg"),
    ("M40 methods total counts calls", 't["methods"] = len(set(c["method"] for c in calls_out))', 't["methods"] = len(calls_out)'),
    ("M41 call without a Sample line accepted", 'if not c["sample"]:', "if False:"),
    ("M42 call without fields accepted", 'if not c["fields"]:', "if False:"),
    ("M43 failed calls are saved as samples", 'and v["result"].get("status") == "success")', 'and v["result"].get("status") != "never")'),
]


def main():
    src = open(os.path.join(HERE, "rpc_doctest.py")).read()
    counts = {"check": 0, "crash": 0, "survived": 0, "bad": 0}
    tmp = tempfile.mkdtemp(prefix="rpc-doctest-mutants-")
    try:
        for name in ("selftest.py", "fake_rpc.py", "REFERENCE.md"):
            shutil.copy(os.path.join(HERE, name), tmp)
        shutil.copytree(os.path.join(HERE, "samples"), os.path.join(tmp, "samples"))
        for name, old, new in MUTANTS:
            if src.count(old) != 1:
                counts["bad"] += 1
                print("%-70s NOT APPLIED (text found %d times)" % (name, src.count(old)))
                continue
            with open(os.path.join(tmp, "rpc_doctest.py"), "w") as f:
                f.write(src.replace(old, new))
            p = subprocess.run([sys.executable, "selftest.py"], cwd=tmp, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, timeout=300)
            out = p.stdout.decode(errors="replace")
            fails = [l for l in out.splitlines() if l.startswith("FAIL ")]
            if "Traceback" in out:
                counts["crash"] += 1
                verdict = "killed by a crash"
            elif p.returncode == 1 and fails:
                counts["check"] += 1
                verdict = "killed by a failed check (%d): %s" % (len(fails), fails[0][5:65])
            else:
                counts["survived"] += 1
                verdict = "SURVIVED"
            print("%-70s %s" % (name, verdict))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("mutants: %d total, %d killed by a failed check, %d killed by a crash, %d survived, %d not applied" % (
        len(MUTANTS), counts["check"], counts["crash"], counts["survived"], counts["bad"]))
    return 0 if counts["check"] == len(MUTANTS) else 1


if __name__ == "__main__":
    sys.exit(main())
