#!/usr/bin/env python3
"""Offline self-test for nunl.py. No network, no node. Exit 0 only if every check passes.

  selftest.py                    run everything, one line per case, totals at the end
  selftest.py --quiet            totals only (failed checks are always printed)
  selftest.py --write-case NAME  print the complete input bundle of one case, to run
                                 `nunl.py check` on it by hand
A crash inside the tool counts as a failed check, not as a crash of the self-test."""
import contextlib
import hashlib
import io
import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import nunl  # noqa: E402

QUIET = "--quiet" in sys.argv
CHECKS = FAILED = 0
SEEN = set()
# Every grade each rule can give. The cases must produce exactly this set.
EXPECTED_SEEN = {
    ("input", "OK"), ("input", "FAIL"), ("node_copy", "OK"), ("node_copy", "WARN"), ("disabled", "OK"),
    ("disabled", "WARN"), ("pending", "OK"), ("pending", "WARN"), ("cap", "OK"), ("cap", "WARN"),
    ("quorum", "OK"), ("quorum", "WARN"), ("quorum", "FAIL"), ("own_key", "OK"), ("own_key", "WARN"),
    ("own_key", "FAIL")}
# SHA-256 of the base58 alphabet used by the earlier tools of this repository
# (manifest-check and others), which were run against real manifests.
ALPHABET_SHA256 = "40df8eb9aead2806b2050b2b68a09b36500485fff59030b4d616d20644a2cacd"
FULL_KEY = re.compile(r"\bn[1-9A-HJ-NP-Za-km-z]{40,}|\b(ED|02|03)[0-9A-F]{64}\b")


def ok(name, cond, detail=""):
    global CHECKS, FAILED
    CHECKS += 1
    if not cond:
        FAILED += 1
        print("FAILED %s %s" % (name, detail))
    return cond


def guarded(name, func):
    """Run func; an exception is one failed check."""
    try:
        return func()
    except Exception as err:  # noqa: BLE001
        ok(name, False, "internal error %s: %s" % (type(err).__name__, err))
        return None


def cli(args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = nunl.main(args)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def run_case(case, tmp):
    name, exp = case["name"], case["expect"]
    before = FAILED
    result = nunl.check(case["bundle"])
    grades = {r[0]: r[1] for r in result["rules"]}
    texts = {r[0]: r[2] for r in result["rules"]}
    SEEN.update(grades.items())
    ok(name + " overall", result["overall"] == exp["overall"], "got %s want %s" % (result["overall"], exp["overall"]))
    ok(name + " grades", grades == exp["grades"], "got %s want %s" % (grades, exp["grades"]))
    ok(name + " rule order", [r[0] for r in result["rules"]] == [r for r in
       ["input", "node_copy", "disabled", "pending", "cap", "quorum", "own_key"] if r in grades])
    for key, want in exp["figures"].items():
        got = result["figures"].get(key, "<missing>")
        ok("%s figure %s" % (name, key), got == want, "got %r want %r" % (got, want))
    for rule, fragments in exp["text"].items():
        for fragment in fragments:
            ok("%s text %s" % (name, rule), fragment in texts.get(rule, ""), "%r not in %r" % (fragment, texts.get(rule)))
    path = os.path.join(tmp, "case.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(case["bundle"], handle)
    code, out, _ = cli(["check", path])
    ok(name + " exit code", code == exp["exit"], "got %s want %s" % (code, exp["exit"]))
    ok(name + " report head", out.startswith("Negative UNL status: %s\n" % exp["overall"]))
    ok(name + " no full key in report", not FULL_KEY.search(out))
    if not QUIET and FAILED == before:
        figs = " ".join("%s=%s" % (k, json.dumps(v, separators=(",", ":"))) for k, v in sorted(exp["figures"].items())
                        if k != "disabled")
        print("PASS case %-42s overall=%-4s exit=%d grades=%s %s" % (
            name, exp["overall"], exp["exit"],
            ",".join("%s:%s" % (r, g) for r, g in grades.items() if g != "OK") or "all-OK", figs))


def test_cases(tmp):
    with open(os.path.join(HERE, "fixtures", "cases.json"), encoding="utf-8") as handle:
        cases = json.load(handle)
    for case in cases:
        guarded("case " + case["name"], lambda case=case: run_case(case, tmp))
    ok("coverage: every grade of every rule is produced, and no other", SEEN == EXPECTED_SEEN,
       "missing %s extra %s" % (sorted(EXPECTED_SEEN - SEEN), sorted(SEEN - EXPECTED_SEEN)))
    for i, case in enumerate(cases):  # dropping any one case must not go unnoticed in the count
        if case["name"] == "own_to_reenable":
            rest = set()
            for other in cases[:i] + cases[i + 1:]:
                rest.update((r[0], r[1]) for r in nunl.check(other["bundle"])["rules"])
            ok("coverage control: without own_to_reenable the own_key WARN grade is missing",
               EXPECTED_SEEN - rest == {("own_key", "WARN")}, str(sorted(EXPECTED_SEEN - rest)))
    return len(cases)


def test_rule_table():
    rows = 0
    with open(os.path.join(HERE, "fixtures", "quorum_table.txt"), encoding="utf-8") as handle:
        for line in handle:
            unl, eff, quorum, cap = map(int, line.split())
            rows += 1
            if nunl.quorum_rule(unl, eff) != quorum or nunl.max_listed(unl) != cap:
                ok("quorum table row %d %d" % (unl, eff), False,
                   "tool %d/%d, compiled C++ %d/%d" % (nunl.quorum_rule(unl, eff), nunl.max_listed(unl), quorum, cap))
    ok("quorum table: 1890 rows from the compiled C++ expression", rows == 1890, str(rows))
    ok("quorum 25/25 is 17", nunl.quorum_rule(25, 25) == 17)
    ok("quorum 25/24 is 17", nunl.quorum_rule(25, 24) == 17)
    ok("quorum 25/23 is 16", nunl.quorum_rule(25, 23) == 16)
    ok("quorum 25/18 is 16 (float floor), not 15", nunl.quorum_rule(25, 18) == 16)
    ok("quorum 35/1 is 21 (the 60 % floor)", nunl.quorum_rule(35, 1) == 21)
    ok("cap 25 is 7, cap 24 is 6, cap 4 is 1", [nunl.max_listed(n) for n in (25, 24, 4)] == [7, 6, 1])
    ok("flag interval is 256", nunl.FLAG_INTERVAL == 256)


def make_key(i, prefix=b"\xed"):
    return prefix + hashlib.sha256(b"selftest key %d" % i).digest()


def expect_bad(name, func, fragment):
    try:
        func()
    except nunl.BadInput as err:
        return ok(name, fragment in str(err), "message %r" % str(err))
    except Exception as err:  # noqa: BLE001
        return ok(name, False, "internal error %s: %s" % (type(err).__name__, err))
    return ok(name, False, "accepted")


def test_keys():
    ok("base58 alphabet is the one used by the earlier tools",
       hashlib.sha256(nunl.B58.encode()).hexdigest() == ALPHABET_SHA256, hashlib.sha256(nunl.B58.encode()).hexdigest())
    ok("alphabet has 58 different characters", len(set(nunl.B58)) == 58 and len(nunl.B58) == 58)
    for i in range(40):
        key = make_key(i, b"\xed" if i % 2 else b"\x02")
        text = nunl.b58_encode_node_public(key)
        ok("round trip %d" % i, nunl.b58_decode_node_public(text) == key and text[0] == "n" and len(text) in (52, 53))
    text = nunl.b58_encode_node_public(make_key(1))
    swapped = text[:-1] + ("r" if text[-1] != "r" else "p")
    expect_bad("changed last character", lambda: nunl.b58_decode_node_public(swapped), "wrong checksum")
    expect_bad("changed middle character", lambda: nunl.b58_decode_node_public(
        text[:20] + ("r" if text[20] != "r" else "p") + text[21:]), "wrong checksum")
    expect_bad("character outside the alphabet", lambda: nunl.b58_decode_node_public(text[:10] + "0" + text[11:]), "not a base58")
    expect_bad("empty key", lambda: nunl.b58_decode_node_public(""), "not a base58")
    expect_bad("key that is not text", lambda: nunl.b58_decode_node_public(12), "not a base58")
    expect_bad("too short", lambda: nunl.b58_decode_node_public(text[:30]), "not a base58")
    expect_bad("too long", lambda: nunl.b58_decode_node_public(text + text), "not a base58")
    raw = bytes([0x1D]) + make_key(1)  # a valid checksum under another type byte
    raw += hashlib.sha256(hashlib.sha256(raw).digest()).digest()[:4]
    number, other = int.from_bytes(raw, "big"), ""
    while number:
        number, rest = divmod(number, 58)
        other = nunl.B58[rest] + other
    expect_bad("other type byte with a right checksum", lambda: nunl.b58_decode_node_public(other), "not a base58")
    ok("hex key upper", nunl.hex_key(make_key(2).hex().upper()) == make_key(2))
    ok("hex key lower", guarded("hex key lower", lambda: nunl.hex_key(make_key(2).hex())) == make_key(2))
    expect_bad("hex key with prefix 04", lambda: nunl.hex_key("04" + "AB" * 32), "not a 33-byte")
    expect_bad("hex key too short", lambda: nunl.hex_key("ED" + "AB" * 31), "not a 33-byte")
    expect_bad("hex key too long", lambda: nunl.hex_key("ED" + "AB" * 33), "not a 33-byte")
    expect_bad("hex key not text", lambda: nunl.hex_key(None), "not a 33-byte")
    ok("key id form", nunl.key_id(make_key(3)) == "k_" + hashlib.sha256(make_key(3)).hexdigest()[:12])
    ok("key id differs per key", nunl.key_id(make_key(3)) != nunl.key_id(make_key(4)))
    index = "2E8A59AA9D3B5B186B0B9E0F62E6C02587CA74A4D778938E957B6357D364B244"
    ok("index of the NegativeUNL object", nunl.NUNL_INDEX == index, nunl.NUNL_INDEX)
    with open(os.path.join(HERE, "run_live.sh"), encoding="utf-8") as handle:
        ok("run_live.sh uses the same index", "INDEX=%s\n" % index in handle.read())


def raws(n=6, negative=(), disabled=(), to_disable=None, to_reenable=None, seq=1000100, quorum=5, own=1,
         own_as_signing=False, found=True):
    """Raw replies as the node gives them, with generated keys."""
    b58 = lambda i: nunl.b58_encode_node_public(make_key(i))  # noqa: E731
    signing = {b58(i): nunl.b58_encode_node_public(make_key(1000 + i)) for i in range(1, n + 1)}
    validators = {"result": {
        "trusted_validator_keys": [b58(i) for i in range(1, n + 1)], "signing_keys": signing,
        "validation_quorum": quorum, "status": "success",
        "validator_list": {"count": 1, "status": "active", "validator_list_threshold": 1},
        "publisher_lists": [{"available": True, "list": [b58(i) for i in range(1, n + 1)], "seq": 3}]}}
    if negative:
        validators["result"]["NegativeUNL"] = [b58(i) for i in negative]
    info = {"validated_ledger": {"seq": seq}, "validation_quorum": quorum,
            "pubkey_validator": "none" if own is None else (signing[b58(own)] if own_as_signing else b58(own)),
            "complete_ledgers": "999000-%d" % seq}
    if found:
        node = {"LedgerEntryType": "NegativeUNL", "Flags": 0, "index": nunl.NUNL_INDEX,
                "DisabledValidators": [{"DisabledValidator": {"PublicKey": make_key(i).hex().upper(), "FirstLedgerSequence": first}}
                                       for i, first in disabled]}
        if not disabled:
            del node["DisabledValidators"]
        if to_disable:
            node["ValidatorToDisable"] = make_key(to_disable).hex().upper()
        if to_reenable:
            node["ValidatorToReEnable"] = make_key(to_reenable).hex().upper()
        entry = {"result": {"index": nunl.NUNL_INDEX, "ledger_index": seq, "node": node, "status": "success"}}
    else:
        entry = {"result": {"error": "entryNotFound", "error_code": 98, "status": "error",
                            "request": {"command": "ledger_entry", "ledger_index": seq}}}
    headers = [{"result": {"ledger": {"ledger_index": str(seq), "close_time": 800000492}, "status": "success"}},
               {"result": {"ledger": {"ledger_index": "999936", "close_time": 800000000}, "status": "success"}},
               {"result": {"error": "lgrNotFound", "status": "error", "request": {"ledger_index": 998912}}}]
    return validators, {"result": {"info": info, "status": "success"}}, entry, headers


def test_extract(tmp):
    kid = lambda i: nunl.key_id(make_key(i))  # noqa: E731
    v, s, e, h = raws(negative=(5,), disabled=((5, 998912),), to_disable=6)
    bundle = guarded("extract", lambda: nunl.extract(v, s, e, h))
    want = {"format": "nunl-bundle-1", "validated_seq": 1000100, "server_info_quorum": 5, "validators_quorum": 5,
            "trusted": sorted(kid(i) for i in range(1, 7)), "negative_rpc": [kid(5)],
            "lists": {"threshold": 1, "available": [True]},
            "nunl_object": {"disabled": [{"key": kid(5), "first_ledger_sequence": 998912}], "to_disable": kid(6),
                            "to_reenable": None},
            "nunl_object_seq": 1000100, "own": kid(1), "headers": {"1000100": 800000492, "999936": 800000000}}
    ok("extract: bundle as written by hand", bundle == want, json.dumps(bundle, sort_keys=True))
    ok("extract: no full key in the bundle", not FULL_KEY.search(json.dumps(bundle)))
    ok("extract control: the raw replies do hold full keys", bool(FULL_KEY.search(json.dumps(v))) and bool(FULL_KEY.search(json.dumps(e))))
    result = guarded("check of extract", lambda: nunl.check(bundle)) or {"rules": [], "figures": {}}
    grades = {r[0]: r[1] for r in result["rules"]}
    ok("extract then check: grades", grades == {"input": "OK", "node_copy": "OK", "disabled": "WARN", "pending": "WARN",
                                                "cap": "OK", "quorum": "WARN", "own_key": "OK"}, str(grades))
    ok("extract then check: time estimated because the old ledger is not held",
       result["figures"].get("disabled", [{}])[0].get("time") == "estimated" and
       result["figures"]["disabled"][0].get("seconds") == 3564)
    b = guarded("extract entryNotFound", lambda: nunl.extract(*raws(found=False)))
    ok("extract: entryNotFound gives no object", b is not None and b["nunl_object"] is None and b["negative_rpc"] == []
       and b["nunl_object_seq"] == 1000100)
    b = guarded("extract empty object", lambda: nunl.extract(*raws()))
    ok("extract: object without a list", b is not None and b["nunl_object"] == {"disabled": [], "to_disable": None, "to_reenable": None})
    b = guarded("extract reenable", lambda: nunl.extract(*raws(negative=(5,), disabled=((5, 998912),), to_reenable=5)))
    ok("extract: ToReEnable", b is not None and b["nunl_object"]["to_reenable"] == kid(5) and b["nunl_object"]["to_disable"] is None)
    b = guarded("extract signing", lambda: nunl.extract(*raws(own=2, own_as_signing=True)))
    ok("extract: a signing key is mapped to its master key", b is not None and b["own"] == kid(2))
    b = guarded("extract none", lambda: nunl.extract(*raws(own=None)))
    ok("extract: pubkey_validator none gives no own key", b is not None and b["own"] is None)
    b = guarded("extract override", lambda: nunl.extract(*raws(own=None), own_key=nunl.b58_encode_node_public(make_key(4))))
    ok("extract: --own-key is used", b is not None and b["own"] == kid(4))
    b = guarded("extract override beats node", lambda: nunl.extract(*raws(own=1), own_key=nunl.b58_encode_node_public(make_key(4))))
    ok("extract: --own-key beats pubkey_validator", b is not None and b["own"] == kid(4))
    b = guarded("extract two disabled", lambda: nunl.extract(*raws(negative=(5, 6), disabled=((6, 999168), (5, 998912)))))
    ok("extract: two disabled keep the ledger's order", b is not None and [d["key"] for d in b["nunl_object"]["disabled"]] == [kid(6), kid(5)]
       and b["negative_rpc"] == sorted([kid(5), kid(6)]))
    v2, s2, e2, h2 = raws()
    del v2["result"]["validator_list"]["validator_list_threshold"]
    b = guarded("extract no threshold", lambda: nunl.extract(v2, s2, e2, h2))
    ok("extract: a missing list threshold is read as 1", b is not None and b["lists"]["threshold"] == 1)
    h2 = h2 + [{"result": {"ledger": {"ledger_index": "1000101", "closed": False}, "status": "success"}}]
    b = guarded("extract open ledger", lambda: nunl.extract(v2, s2, e2, h2))
    ok("extract: a ledger without a close time is left out", b is not None and b["headers"] == {"1000100": 800000492, "999936": 800000000},
       str(b and b["headers"]))
    expect_bad("extract: validators without result", lambda: nunl.extract({}, s, e, h), "validators: no result object")
    expect_bad("extract: server_info not synced", lambda: nunl.extract(v, {"result": {"info": {}}}, e, h), "no validated_ledger")
    expect_bad("extract: no trusted keys", lambda: nunl.extract({"result": {}}, s, e, h), "no trusted_validator_keys")
    expect_bad("extract: another ledger object", lambda: nunl.extract(v, s, {"result": {"node": {"LedgerEntryType": "FeeSettings"}}}, h),
               "neither a NegativeUNL object nor entryNotFound")
    expect_bad("extract: another error", lambda: nunl.extract(v, s, {"result": {"error": "lgrNotFound"}}, h),
               "neither a NegativeUNL object nor entryNotFound")
    expect_bad("extract: ledger_entry without result", lambda: nunl.extract(v, s, [], h), "ledger_entry: no result object")
    broken = json.loads(json.dumps(v))
    broken["result"]["trusted_validator_keys"][0] = broken["result"]["trusted_validator_keys"][0][:-1] + "0"
    expect_bad("extract: a trusted key that is not base58", lambda: nunl.extract(broken, s, e, h), "not a base58")
    broken = json.loads(json.dumps(e))
    broken["result"]["node"]["DisabledValidators"] = [{"Other": {}}]
    expect_bad("extract: malformed DisabledValidators", lambda: nunl.extract(v, s, broken, h), "malformed DisabledValidators entry")
    broken = json.loads(json.dumps(e))
    broken["result"]["node"]["DisabledValidators"][0]["DisabledValidator"]["PublicKey"] = "XYZ"
    expect_bad("extract: a disabled key that is not hex", lambda: nunl.extract(v, s, broken, h), "not a 33-byte public key")
    paths = []
    for name, doc in (("v", v), ("s", s), ("e", e), ("h0", h[0]), ("h1", h[1]), ("h2", h[2])):
        paths.append(os.path.join(tmp, name + ".json"))
        with open(paths[-1], "w", encoding="utf-8") as handle:
            json.dump(doc, handle)
    code, out, _ = cli(["extract", "--validators", paths[0], "--server-info", paths[1], "--nunl", paths[2],
                        "--header", paths[3], "--header", paths[4], "--header", paths[5]])
    ok("extract command: exit 0 and the same bundle", code == 0 and guarded("parse", lambda: json.loads(out)) == want)
    code, _, err = cli(["extract", "--validators", paths[1], "--server-info", paths[1], "--nunl", paths[2]])
    ok("extract command: wrong file gives exit 3 and a message", code == 3 and "no trusted_validator_keys" in err, err)
    code, _, err = cli(["extract", "--validators", os.path.join(tmp, "missing.json"), "--server-info", paths[1], "--nunl", paths[2]])
    ok("extract command: missing file gives exit 3", code == 3 and "cannot read JSON" in err, err)


def test_commands(tmp):
    code, out, _ = cli(["table", "25"])
    want = ("disabled  counting  quorum  can still drop out\n"
            "       0        25      17  8\n       1        24      17  7\n       2        23      16  7\n"
            "       3        22      16  6\n       4        21      16  5\n       5        20      16  4\n"
            "       6        19      16  3\n       7        18      16  2\n")
    ok("table 25", code == 0 and out == want, repr(out))
    code, _, err = cli(["table", "0"])
    ok("table 0 is refused", code == 3 and "at least 1" in err)
    path = os.path.join(tmp, "garbage.json")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("{not json")
    code, out, _ = cli(["check", path])
    ok("check: a file that is not JSON is FAIL, exit 2", code == 2 and "input     FAIL garbage.json: cannot read JSON" in out, out)
    code, out, _ = cli(["check", os.path.join(tmp, "nothing.json")])
    ok("check: a missing file is FAIL, exit 2", code == 2 and "cannot read JSON" in out, out)
    with open(os.path.join(HERE, "fixtures", "cases.json"), encoding="utf-8") as handle:
        case = next(c for c in json.load(handle) if c["name"] == "one_disabled_other")
    path, out_path = os.path.join(tmp, "b.json"), os.path.join(tmp, "r.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(case["bundle"], handle)
    code, out, _ = cli(["check", path, "--json", out_path])
    with open(out_path, encoding="utf-8") as handle:
        saved = json.load(handle)
    ok("check --json writes the result that was reported", code == 1 and saved == json.loads(json.dumps(nunl.check(case["bundle"])))
       and all(("  %-9s %-4s %s" % tuple(r)) in out for r in saved["rules"]))
    src = os.path.join(tmp, "src")
    os.mkdir(src)
    with open(os.path.join(src, "A.cpp"), "w", encoding="utf-8") as handle:
        handle.write("one\nstatic int x = 256;\nthree\n")
    data = {"source": {"repo": "x/y", "commit": "c"}, "refs": {"r1": {"file": "dir/A.cpp", "line": 2, "expect": "x = 256"},
                                                                "r2": {"file": "dir/A.cpp", "line": 3, "expect": "three"}}}
    ok("refs: matching citations", guarded("refs", lambda: nunl.check_refs(data, src)) == (2, 1, []))
    data["refs"]["r1"]["line"] = 1
    got = guarded("refs", lambda: nunl.check_refs(data, src))
    ok("refs: a citation one line off is reported", got is not None and got[2] == ["r1: dir/A.cpp line 1 does not contain 'x = 256'"], str(got))
    data["refs"]["r1"]["line"] = 99
    got = guarded("refs", lambda: nunl.check_refs(data, src))
    ok("refs: a line past the end is reported", got is not None and len(got[2]) == 1)
    good = os.path.join(tmp, "good")
    os.mkdir(good)
    by_file = {}
    for ref in nunl.load_refs()["refs"].values():
        by_file.setdefault(os.path.basename(ref["file"]), {})[ref["line"]] = ref["expect"]
    for name, wanted in by_file.items():
        with open(os.path.join(good, name), "w", encoding="utf-8") as handle:
            handle.write("\n".join(wanted.get(n, "") for n in range(1, max(wanted) + 1)) + "\n")
    code, out, _ = cli(["refs", good])
    count = len(nunl.load_refs()["refs"])
    ok("refs command: all match gives exit 0", code == 0 and out.endswith("citations checked=%d files=%d mismatches=0\n" % (count, len(by_file))), out[-200:])
    code, out, _ = cli(["refs", src])
    ok("refs command: missing files are mismatches, exit 1", code == 1 and out.endswith("mismatches=%d\n" % count) and out.startswith("MISMATCH "), out[-200:])
    code, _, err = cli(["refs"])
    ok("refs without a source is refused", code == 3 and "--fetch" in err)
    refs = nunl.load_refs()
    ok("refs.json: every citation has file, line and text", len(refs["refs"]) >= 30 and all(
        isinstance(r.get("file"), str) and isinstance(r.get("line"), int) and r.get("expect") for r in refs["refs"].values()))
    with open(os.path.join(HERE, "RUNBOOK.md"), encoding="utf-8") as handle:
        runbook = handle.read()
    cited = set(re.findall(r"\[`([a-z_0-9]+)`\]\(https://github.com/", runbook))
    ok("RUNBOOK.md cites only citations that exist", cited <= set(refs["refs"]), str(sorted(cited - set(refs["refs"]))))
    ok("every citation in refs.json is used in RUNBOOK.md", set(refs["refs"]) <= cited, str(sorted(set(refs["refs"]) - cited)))
    for name, ref in refs["refs"].items():
        link = "%s#L%d" % (ref["file"], ref["line"])
        if not ok("RUNBOOK.md links %s to its line" % name, link in runbook, link):
            break


def main():
    if "--write-case" in sys.argv:
        name = sys.argv[sys.argv.index("--write-case") + 1]
        with open(os.path.join(HERE, "fixtures", "cases.json"), encoding="utf-8") as handle:
            for case in json.load(handle):
                if case["name"] == name:
                    print(json.dumps(case["bundle"], indent=1, sort_keys=True))
                    return 0
        print("no such case: %s" % name, file=sys.stderr)
        return 3
    with tempfile.TemporaryDirectory(prefix="nunl-selftest-") as tmp:
        cases = guarded("cases", lambda: test_cases(tmp)) or 0
        guarded("rule table", test_rule_table)
        guarded("keys", test_keys)
        guarded("extract", lambda: test_extract(tmp))
        guarded("commands", lambda: test_commands(tmp))
    print("SELFTEST cases=%d checks=%d failed=%d %s" % (cases, CHECKS, FAILED, "PASS" if not FAILED else "FAIL"))
    return 0 if not FAILED else 1


if __name__ == "__main__":
    sys.exit(main())
