#!/usr/bin/env python3
"""selftest.py - offline tests for rpc_doctest.py. Standard library only, no network, no node.

Uses the shipped REFERENCE.md and samples/. Prints one line per check and a count; exit 1 if any failed.
The negative controls remove, and then change the type of, every required field of every shipped
sample, one at a time, and expect the checker to name exactly that field.
"""
import contextlib
import copy
import io
import json
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import rpc_doctest as T  # noqa: E402

REF = os.path.join(HERE, "REFERENCE.md")
SAMPLES = os.path.join(HERE, "samples")
PASSED, FAILED = [], []


def check(name, cond):
    (PASSED if cond else FAILED).append(name)
    print("%s %s" % ("PASS" if cond else "FAIL", name))


def run_cli(argv):
    """Run the tool in-process; returns (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = T.main(argv)
    return code, out.getvalue(), err.getvalue()


def status(result, call_id, path):
    for c in result.get("calls", []):
        if c.get("id") == call_id:
            for f in c.get("fields", []):
                if f.get("path") == path:
                    return f.get("status") or ""
    return ""


def one_call(rows, request='{"method": "fee", "params": [{}]}'):
    text = "## t\n\nRequest: `%s`\nSample: `samples/t.json`\n\n| Field path | Type | a | b |\n| --- | --- | --- | --- |\n" % request
    return text + "".join("| `%s` | %s | x | y |\n" % r for r in rows)


def field_status(doc, path, type_cell):
    calls, errors = T.parse_reference(one_call([(path, type_cell)]))
    if errors or not calls or not calls[0]["fields"]:
        return "PARSE_ERROR"
    return T.check_field(doc, calls[0]["fields"][0]).get("status") or ""


def errors_of(text):
    return T.parse_reference(text)[1]


def has_error(text, needle):
    return any(needle in e for e in errors_of(text))


def set_at(doc, segs, action):
    """Apply action(container, key) at the first instance of a path. Returns True when applied."""
    cur = doc
    for i, (kind, name) in enumerate(segs):
        last = i == len(segs) - 1
        if kind == "key":
            if not isinstance(cur, dict) or name not in cur:
                return False
            if last:
                action(cur, name)
                return True
            cur = cur[name]
        elif kind == "each":
            if not isinstance(cur, list) or not cur:
                return False
            if last:
                action(cur, 0)
                return True
            cur = cur[0]
        else:
            if not isinstance(cur, dict) or not cur:
                return False
            k = sorted(cur)[0]
            if last:
                action(cur, k)
                return True
            cur = cur[k]
    return False


def other_type_value(expected):
    """A value whose JSON type is none of the documented ones."""
    for v in ("text", 7, 1.5, True, {"k": 1}, [1], None):
        if not T.type_ok(T.json_type(v), expected):
            return v
    return None


def test_parser():
    text = T.read_text(REF)
    calls, errors = T.parse_reference(text)
    check("shipped reference parses with 0 errors", errors == [])
    check("shipped reference has 14 call sections", len(calls) == 14)
    check("shipped reference names 13 distinct methods", len(set(c["method"] for c in calls)) == 13)
    check("every call has a sample file and at least 2 fields",
          bool(calls) and all(c["sample"] and len(c["fields"]) >= 2 for c in calls))
    check("every call documents result.status", bool(calls) and all(
        any(f["path"] == "result.status" for f in c["fields"]) for c in calls))
    n_rows = len(re.findall(r"(?m)^\| `result", text))
    check("every table row that starts with a result path became a field",
          n_rows > 0 and n_rows == sum(len(c["fields"]) for c in calls))
    check("optional flag is read from the type cell", T.parse_type_cell("object, optional") == (["object"], True))
    check("two types are read from the type cell", T.parse_type_cell("boolean or string") == (["boolean", "string"], False))
    check("unknown type word is rejected", T.parse_type_cell("text") is None)
    check("empty type cell is rejected", T.parse_type_cell("") is None)
    check("unknown type in a row is a parse error", has_error(one_call([("result.x", "strng")]), "unknown type"))
    check("path not starting at result is a parse error", has_error(one_call([("info.x", "string")]), "not a path"))
    check("duplicate path is a parse error",
          has_error(one_call([("result.x", "string"), ("result.x", "integer")]), "documented twice"))
    check("row before any Request line is a parse error",
          has_error("## t\n\n| `result.x` | string | a | b |\n", "not under a call section"))
    check("Request that is not JSON is a parse error", has_error(one_call([("result.x", "string")], "{method"), "not a usable"))
    check("call without fields is a parse error", has_error(one_call([]), "documents no fields"))
    check("call without a Sample line is a parse error",
          has_error("## t\n\nRequest: `{\"method\": \"fee\", \"params\": [{}]}`\n\n| `result.x` | string | a | b |\n", "no Sample line"))
    check("two sections with the same name is a parse error",
          has_error(one_call([("result.x", "string")]) + one_call([("result.x", "string")]), "second call section"))
    check("empty document is a parse error", has_error("just prose\n", "no call sections"))
    check("a good one-call document has no errors", errors_of(one_call([("result.x", "string")])) == [])


def test_read_only_guard():
    row = [("result.status", "string")]
    for method in ("stop", "connect", "ledger_accept", "log_level", "submit", "sign", "validation_create", "peer_reservations_add"):
        check("reference naming %s is refused" % method,
              has_error(one_call(row, '{"method": "%s", "params": [{}]}' % method), "not on the read-only list"))
    check("feature with a vetoed parameter is refused",
          has_error(one_call(row, '{"method": "feature", "params": [{"feature": "X", "vetoed": true}]}'), "not on the read-only list"))
    check("ledger with full set is refused",
          has_error(one_call(row, '{"method": "ledger", "params": [{"ledger_index": "closed", "full": true}]}'), "not on the read-only list"))
    check("server_info with a parameter is refused",
          has_error(one_call(row, '{"method": "server_info", "params": [{"counters": true}]}'), "not on the read-only list"))
    check("request with a second params object is refused",
          has_error(one_call(row, '{"method": "fee", "params": [{}, {}]}'), "not a usable"))
    check("ledger validated is allowed", T.request_allowed("ledger", {"ledger_index": "validated"}))
    check("plain feature is allowed", T.request_allowed("feature", {}))
    raised = False
    try:
        T.send({"method": "stop", "params": {}}, "true", None, 5)
    except RuntimeError:
        raised = True
    check("send() itself refuses a method that is not on the list", raised)
    check("the read-only list holds 13 methods", len(T.READ_ONLY) == 13)


def test_types_and_paths():
    doc = {"result": {"s": "a", "i": 3, "f": 1.5, "b": True, "n": None, "o": {"k": 1}, "a": [1, 2],
                      "empty": [], "emptyobj": {},
                      "list": [{"x": 1, "opt": "q"}, {"x": 2}, {"x": 3}],
                      "mixed": [{"x": 1}, {"x": "one"}],
                      "map": {"AAAA": {"v": True}, "BBBB": {"v": False}},
                      "nested": [{"p": ["a", "b"]}, {"p": []}]}}
    for path, cell, want in (
            ("result.s", "string", "OK"), ("result.i", "integer", "OK"), ("result.f", "number", "OK"),
            ("result.i", "number", "OK"), ("result.f", "integer", "TYPE_MISMATCH"),
            ("result.b", "boolean", "OK"), ("result.b", "integer", "TYPE_MISMATCH"),
            ("result.i", "boolean", "TYPE_MISMATCH"), ("result.n", "null", "OK"),
            ("result.n", "string", "TYPE_MISMATCH"), ("result.o", "object", "OK"),
            ("result.a", "array", "OK"), ("result.a", "object", "TYPE_MISMATCH"),
            ("result.s", "integer or string", "OK"), ("result.s", "integer or boolean", "TYPE_MISMATCH"),
            ("result.gone", "string", "MISSING"), ("result.gone", "string, optional", "ABSENT_OPTIONAL"),
            ("result.o.gone", "string", "MISSING"), ("result.gone.deeper", "string, optional", "ABSENT_OPTIONAL"),
            ("result.a[]", "integer", "OK"), ("result.a[]", "string", "TYPE_MISMATCH"),
            ("result.empty[]", "string", "UNVERIFIED_EMPTY"), ("result.emptyobj.*", "string", "UNVERIFIED_EMPTY"),
            ("result.list[].x", "integer", "OK"), ("result.list[].opt", "string", "MISSING"),
            ("result.list[].opt", "string, optional", "OK"), ("result.list[].opt", "integer, optional", "TYPE_MISMATCH"),
            ("result.mixed[].x", "integer", "TYPE_MISMATCH"), ("result.mixed[].x", "integer or string", "OK"),
            ("result.map.*.v", "boolean", "OK"), ("result.map.*.v", "string", "TYPE_MISMATCH"),
            ("result.map.*.gone", "string", "MISSING"),
            ("result.s[]", "string", "TYPE_MISMATCH"), ("result.s.*", "string", "TYPE_MISMATCH"),
            ("result.o[]", "integer", "TYPE_MISMATCH"), ("result.a.*", "integer", "TYPE_MISMATCH"),
            ("result.nested[].p[]", "string", "OK"), ("result.nested[].p[]", "integer", "TYPE_MISMATCH")):
        check("path %s as '%s' gives %s" % (path, cell, want), field_status(doc, path, cell) == want)
    calls, _ = T.parse_reference(one_call([("result.list[].opt", "string")]))
    f = T.check_field(doc, calls[0]["fields"][0]) if calls else {}
    check("missing-in-some count is 2 of 3", (f.get("missing_instances"), f.get("instances")) == (2, 3))
    calls, _ = T.parse_reference(one_call([("result.mixed[].x", "integer")]))
    f = T.check_field(doc, calls[0]["fields"][0]) if calls else {}
    check("wrong-type count is 1 and seen types list both", (f.get("wrong_type_instances"), f.get("seen_types")) == (1, ["integer", "string"]))
    calls, _ = T.parse_reference(one_call([("result.nested[].p[]", "string")]))
    f = T.check_field(doc, calls[0]["fields"][0]) if calls else {}
    check("an empty inner array is counted next to checked values", (f.get("present"), f.get("empty_parents")) == (2, 1))


def load_shipped():
    text = T.read_text(REF)
    calls, _ = T.parse_reference(text)
    docs = {}
    for c in calls:
        with open(os.path.join(SAMPLES, os.path.basename(c["sample"]))) as fh:
            docs[c["id"]] = json.load(fh)
    return text, calls, docs


def test_shipped_samples_and_controls():
    text, calls, docs = load_shipped()
    base = T.run_check(text, calls, docs, "samples")
    t = base.get("totals", {})
    check("shipped samples: no missing field", t.get("MISSING") == 0)
    check("shipped samples: no type mismatch", t.get("TYPE_MISMATCH") == 0)
    check("shipped samples: no failed call", t.get("calls_failed") == 0)
    check("shipped samples: exit code 0", base.get("exit_code") == 0)
    check("shipped samples: counts add up to the documented total",
          t.get("documented") == sum(t.get(s, 0) for s in T.STATUSES) and t.get("documented", 0) > 0)
    check("shipped samples: totals count 14 calls and 13 methods", (t.get("calls"), t.get("methods")) == (14, 13))
    removed = retyped = removed_ok = retyped_ok = only_that = status_removed = status_ok = 0
    for c in calls:
        for f in c["fields"]:
            if status(base, c["id"], f["path"]) != "OK":
                continue
            segs = T.split_path(f["path"])
            # control 1: remove the field (for a path ending in [] or *, remove the array or object itself)
            key_segs = list(segs)
            while key_segs and key_segs[-1][0] != "key":
                key_segs.pop()
            d = copy.deepcopy(docs)
            if set_at(d[c["id"]], key_segs, lambda box, k: box.pop(k)):
                res = T.run_check(text, calls, d, "samples")
                got = status(res, c["id"], f["path"])
                if f["path"] == "result.status":
                    want_ok = res["calls"][[x["id"] for x in calls].index(c["id"])]["status"] == "CALL_FAILED"
                    status_removed += 1
                    status_ok += 1 if want_ok else 0
                elif f["optional"]:
                    want_ok = got in ("OK", "ABSENT_OPTIONAL")
                else:
                    removed += 1
                    want_ok = got == "MISSING" and res.get("exit_code") == 1
                    removed_ok += 1 if want_ok else 0
                if not want_ok:
                    print("FAIL-DETAIL remove %s %s -> %s" % (c["id"], f["path"], got))
            # control 2: give the field a value of an undocumented type
            wrong = other_type_value(f["types"])
            d = copy.deepcopy(docs)
            if f["path"] != "result.status" and set_at(d[c["id"]], segs, lambda box, k: box.__setitem__(k, wrong)):
                res = T.run_check(text, calls, d, "samples")
                got = status(res, c["id"], f["path"])
                retyped += 1
                good = got == "TYPE_MISMATCH" and res.get("exit_code") == 1
                retyped_ok += 1 if good else 0
                if not good:
                    print("FAIL-DETAIL retype %s %s -> %s" % (c["id"], f["path"], got))
                same_call_bad = [x["path"] for cc in res["calls"] if cc["id"] == c["id"] for x in cc["fields"]
                                 if x["status"] == "TYPE_MISMATCH" and not x["path"].startswith(f["path"])]
                only_that += 0 if same_call_bad else 1
    print("INFO negative controls: %d required fields removed, %d fields retyped" % (removed, retyped))
    check("removing any required field is reported as MISSING for that field", removed > 50 and removed_ok == removed)
    check("removing result.status makes each of the 14 calls CALL_FAILED", status_removed == 14 and status_ok == 14)
    check("retyping any confirmed field is reported as TYPE_MISMATCH for that field", retyped > 100 and retyped_ok == retyped)
    check("a retyped field causes no mismatch on an unrelated path", retyped > 0 and only_that == retyped)
    d = copy.deepcopy(docs)
    d["fee"] = {"result": {"status": "error", "error": "noPermission"}}
    res = T.run_check(text, calls, d, "samples")
    fee = [c for c in res["calls"] if c["id"] == "fee"]
    check("an error response marks the call CALL_FAILED with the error text",
          bool(fee) and fee[0]["status"] == "CALL_FAILED" and fee[0]["error"] == "noPermission")
    check("a failed call leaves its fields NOT_CHECKED and exits 1",
          bool(fee) and fee[0]["counts"]["NOT_CHECKED"] == fee[0]["counts"]["documented"] and res["exit_code"] == 1)
    d = copy.deepcopy(docs)
    d["fee"] = "not an object"
    res = T.run_check(text, calls, d, "samples")
    check("a response that is not an object is CALL_FAILED", res["totals"]["calls_failed"] == 1)
    d = copy.deepcopy(docs)
    d["fee"]["result"]["brand_new_field"] = 1
    d["fee"]["result"]["drops"]["another"] = "1"
    res = T.run_check(text, calls, d, "samples")
    fee = [c for c in res["calls"] if c["id"] == "fee"]
    check("fields the reference does not name are listed as extra paths",
          bool(fee) and fee[0]["extra_paths"] == ["result.brand_new_field", "result.drops.another"] and res["exit_code"] == 0)
    a = T.dump_json(T.run_check(text, calls, docs, "samples"))
    b = T.dump_json(T.run_check(text, calls, copy.deepcopy(docs), "samples"))
    check("two checks of the same samples give identical bytes", a == b)
    check("strict mode turns an unverifiable field into exit 1",
          T.exit_code_for({"MISSING": 0, "TYPE_MISMATCH": 0, "calls_failed": 0, "UNVERIFIED_EMPTY": 1}, True) == 1
          and T.exit_code_for({"MISSING": 0, "TYPE_MISMATCH": 0, "calls_failed": 0, "UNVERIFIED_EMPTY": 1}, False) == 0)
    check("exit code is 1 for one missing field", T.exit_code_for({"MISSING": 1, "TYPE_MISMATCH": 0, "calls_failed": 0, "UNVERIFIED_EMPTY": 0}) == 1)
    check("exit code is 1 for one type mismatch", T.exit_code_for({"MISSING": 0, "TYPE_MISMATCH": 1, "calls_failed": 0, "UNVERIFIED_EMPTY": 0}) == 1)
    check("exit code is 1 for one failed call", T.exit_code_for({"MISSING": 0, "TYPE_MISMATCH": 0, "calls_failed": 1, "UNVERIFIED_EMPTY": 0}) == 1)


def test_extra_path_matching():
    check("* in the reference matches any key", T.path_matches("result.a.*.b", "result.a.full.b"))
    check("a named key does not match another key", not T.path_matches("result.a.x.b", "result.a.y.b"))
    check("[] must line up", not T.path_matches("result.a.b", "result.a[].b") and T.path_matches("result.a[].b", "result.a[].b"))
    check("a shorter path does not match a longer one", not T.path_matches("result.a", "result.a.b"))
    leaves = set()
    T.leaf_paths({"A1B2C3D4E5F60718": {"v": 1}, "12345": 2, "name": [{"q": 1}, {"r": []}]}, ["result"], leaves)
    check("volatile keys become * and arrays get [] in leaf paths",
          leaves == {"result.*.v", "result.*", "result.name[].q", "result.name[].r"})


def test_redact_and_trim():
    key = "n" + "H9" * 26                     # built here so no key-shaped text is in this file
    ip = ".".join(["203", "0", "113", "77"])
    raw = {"result": {"status": "success",
                      "info": {"hostid": "myhost", "pubkey_node": key, "pubkey_validator": key, "peers": 21,
                               "ports": [{"port": "5005", "protocol": ["http"]}],
                               "note": "peer %s:2559 key %s and [2001:db8::1]:2559" % (ip, key)},
                      "peers": [{"address": ip + ":2559", "public_key": key, "protocol": "XRPL/2.2", "uptime": 5}],
                      "signing_keys": {key: key},
                      "peer_positions": {"ABCDEF0123456789ABCDEF": {"peer_id": "zzz", "propose_seq": 1}},
                      "trusted": [key, key]}}
    red = T.redact(raw)
    text = json.dumps(red)
    check("no key-shaped text is left after redaction", T.NODE_KEY.search(text) is None)
    check("no IPv4 address is left after redaction", re.search(r"\d{1,3}(\.\d{1,3}){3}", text) is None)
    check("no bracketed IPv6 address is left after redaction", "2001:db8" not in text)
    check("host name is replaced", red["result"]["info"].get("hostid") == "REDACTED")
    check("ports keep their shape with values replaced",
          red["result"]["info"].get("ports") == [{"port": "REDACTED", "protocol": ["REDACTED"]}])
    check("a peer's protocol string is kept", red["result"]["peers"][0].get("protocol") == "XRPL/2.2")
    check("key-shaped object keys are renamed", list(red["result"].get("signing_keys", {})) == ["nREDACTED-1"])
    check("consensus peer ids are renamed", list(red["result"].get("peer_positions", {})) == ["PEER-1"])
    check("numbers survive redaction", red["result"]["info"].get("peers") == 21 and red["result"]["peers"][0].get("uptime") == 5)
    a, b = set(), set()
    T.leaf_paths(raw, ["r"], a)
    T.leaf_paths(red, ["r"], b)
    check("redaction keeps every path", a == b)

    def types(v, p, out):
        out[p] = T.json_type(v)
        if isinstance(v, dict):
            for k in v:
                types(v[k], p + "." + T.norm_seg(k), out)
        elif isinstance(v, list):
            for x in v:
                types(x, p + "[]", out)
    ta, tb = {}, {}
    types(raw, "", ta)
    types(red, "", tb)
    check("redaction keeps every JSON type", ta == tb)
    check("redacting twice changes nothing more", T.redact(red) == red)
    tmp = tempfile.mkdtemp(prefix="rpc-doctest-selftest-")
    try:
        call = {"id": "server_info", "method": "server_info", "params": {}, "sample": "samples/server_info.json"}
        idx = T.save_samples([call], {"server_info": raw}, tmp, 3, "2026-01-01T00:00:00Z")
        saved = T.read_text(os.path.join(tmp, "server_info.json")) if os.path.exists(os.path.join(tmp, "server_info.json")) else key
        check("a saved sample is redacted on the way to disk",
              T.NODE_KEY.search(saved) is None and ip not in saved and "myhost" not in saved and len(saved) > 50)
        check("the sample index names the file, the call and the time",
              list(idx.get("files", {})) == ["server_info.json"] and idx.get("collected_at") == "2026-01-01T00:00:00Z")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    items = [{"a": 1}, {"a": 2}, {"a": 3, "rare": True}, {"a": 4}, {"a": 5, "other": "x"}, {"a": 6}]
    stats = {"arrays_trimmed": 0, "objects_trimmed": 0, "items_dropped": 0}
    out = T.trim({"list": items}, 3, stats)
    check("trim keeps the items that show new field names", out.get("list") == [items[0], items[2], items[4]])
    check("trim counts what it dropped", stats == {"arrays_trimmed": 1, "objects_trimmed": 0, "items_dropped": 3})
    stats = {"arrays_trimmed": 0, "objects_trimmed": 0, "items_dropped": 0}
    obj = dict(("%016X" % i, {"enabled": True} if i < 4 else {"enabled": False, "count": i}) for i in range(6))
    out = T.trim(obj, 3, stats)
    check("trim shortens an object with volatile keys and keeps both shapes",
          len(out) == 2 and stats["objects_trimmed"] == 1 and stats["items_dropped"] == 4
          and sorted(len(v) for v in out.values()) == [1, 2])
    named = dict(("field%d" % i, i) for i in range(10))
    check("trim leaves an object with ordinary keys alone", T.trim(named, 3, dict(stats)) == named)
    check("trim leaves a short array alone", T.trim([1, 2, 3], 3, dict(stats)) == [1, 2, 3])


def test_cli_and_fake_live():
    tmp = tempfile.mkdtemp(prefix="rpc-doctest-selftest-")
    try:
        code, out, _ = run_cli(["paths", "--reference", REF])
        check("paths command exits 0 and prints the totals line", code == 0 and re.search(r"(?m)^calls=14 methods=13 fields=\d+ errors=0$", out) is not None)
        bad_ref = os.path.join(tmp, "bad.md")
        with open(bad_ref, "w") as f:
            f.write(one_call([("result.status", "string")], '{"method": "stop", "params": [{}]}'))
        code, out, _ = run_cli(["paths", "--reference", bad_ref])
        check("paths command exits 2 on a refused method", code == 2 and "ERROR" in out)
        code, _, err = run_cli(["check", "--reference", bad_ref, "--samples", SAMPLES])
        check("check command exits 2 on a refused method and sends nothing", code == 2 and "refused" in err)
        code, _, err = run_cli(["check", "--reference", REF])
        check("check without a source exits 2", code == 2 and "exactly one" in err)
        code, _, err = run_cli(["check", "--reference", REF, "--samples", SAMPLES, "--live-url", "http://localhost:1"])
        check("check with two sources exits 2", code == 2 and "exactly one" in err)
        code, _, _ = run_cli(["nonsense"])
        check("unknown command exits 2", code == 2)
        res_a = os.path.join(tmp, "samples_result.json")
        code, out, _ = run_cli(["check", "--reference", REF, "--samples", SAMPLES, "--out", res_a])
        check("check on shipped samples exits 0", code == 0)
        check("check prints a TOTAL line with missing=0 type_mismatch=0", re.search(r"(?m)^TOTAL .*missing=0 type_mismatch=0 .*exit=0$", out) is not None)
        # a copy of the samples with one field removed and one retyped
        broken = os.path.join(tmp, "broken")
        shutil.copytree(SAMPLES, broken)
        p = os.path.join(broken, "fee.json")
        with open(p) as f:
            d = json.load(f)
        d["result"]["drops"].pop("base_fee", None)
        d["result"]["ledger_current_index"] = "12"
        with open(p, "w") as f:
            json.dump(d, f)
        code, out, _ = run_cli(["check", "--reference", REF, "--samples", broken])
        check("check on a broken copy exits 1", code == 1)
        check("the missing field is named in the output", re.search(r"(?m)^MISSING +fee +result\.drops\.base_fee ", out) is not None)
        check("the retyped field is named in the output", re.search(r"(?m)^TYPE_MISMATCH +fee +result\.ledger_current_index .*seen string", out) is not None)
        check("the TOTAL line counts 1 missing and 1 mismatch", "missing=1 type_mismatch=1" in out)
        os.remove(os.path.join(broken, "peers.json"))
        code, out, _ = run_cli(["check", "--reference", REF, "--samples", broken])
        check("a sample file that is gone is a failed call", code == 1 and "calls_failed=1" in out and "CALL_FAILED: sample file missing" in out)
        # live path against the fake node
        log = os.path.join(tmp, "requests.log")
        saved = os.path.join(tmp, "saved")
        res_l = os.path.join(tmp, "live_result.json")
        import shlex
        cmd = " ".join(shlex.quote(x) for x in (sys.executable, os.path.join(HERE, "fake_rpc.py"), SAMPLES, log))
        code, out, _ = run_cli(["check", "--reference", REF, "--live-exec", cmd, "--save-samples", saved,
                                "--out", res_l, "--now", "2026-01-01T00:00:00Z"])
        check("live check against the fake node exits 0", code == 0)
        sent = [json.loads(x) for x in T.read_text(log).splitlines()] if os.path.exists(log) else []
        check("exactly 14 requests were sent", len(sent) == 14)
        check("every request sent is on the read-only list",
              bool(sent) and all(T.request_allowed(s.get("method"), s.get("params")) for s in sent))
        live = json.loads(T.read_text(res_l)) if os.path.exists(res_l) else {}
        check("live result records mode, time and build version",
              (live.get("mode"), live.get("checked_at")) == ("live", "2026-01-01T00:00:00Z") and isinstance(live.get("build_version"), str))
        names = sorted(os.listdir(saved)) if os.path.isdir(saved) else []
        check("save-samples wrote 14 samples and an index", len(names) == 15 and "INDEX.json" in names)
        code, out, _ = run_cli(["check", "--reference", REF, "--samples", saved])
        check("the samples just saved pass the check", code == 0)
        idx = json.loads(T.read_text(os.path.join(saved, "INDEX.json"))) if names else {}
        import hashlib
        check("index hashes match the saved files", bool(idx.get("files")) and all(
            hashlib.sha256(open(os.path.join(saved, n), "rb").read()).hexdigest() == v.get("sha256")
            for n, v in idx.get("files", {}).items()))
        saved2 = os.path.join(tmp, "saved2")
        cmd2 = " ".join(shlex.quote(x) for x in (sys.executable, os.path.join(HERE, "fake_rpc.py"), broken))
        code, out, _ = run_cli(["check", "--reference", REF, "--live-exec", cmd2, "--save-samples", saved2])
        names2 = sorted(os.listdir(saved2)) if os.path.isdir(saved2) else []
        check("a call that failed on the live side is not saved as a sample",
              code == 1 and "calls_failed=1" in out and len(names2) == 14 and "peers.json" not in names2)
        dead = "%s -c pass" % shlex.quote(sys.executable)
        code, out, _ = run_cli(["check", "--reference", REF, "--live-exec", dead])
        check("a node that answers nothing gives 14 failed calls and exit 1", code == 1 and "calls_failed=14" in out)
        fnd = os.path.join(tmp, "FINDINGS.md")
        code, _, _ = run_cli(["report", "--live", res_l, "--samples", res_a, "--out", fnd])
        text = T.read_text(fnd) if os.path.exists(fnd) else ""
        check("report exits 0 and writes the totals table", code == 0 and "| Documented fields | %d | %d |" % (
            live.get("totals", {}).get("documented", -1), live.get("totals", {}).get("documented", -1)) in text)
        check("report lists every field that is not OK on the live side",
              all(("`%s` in %s: %s" % (f["path"], c["id"], f["status"])) in text
                  for c in live.get("calls", []) for f in c["fields"] if f["status"] != "OK") and bool(live))
        code, _, _ = run_cli(["report", "--live", os.path.join(tmp, "nope.json"), "--samples", res_a, "--out", fnd])
        check("report with a missing input exits 2", code == 2)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_shipped_samples_are_clean():
    pat = re.compile(r"n[1-9A-HJ-NP-Za-km-z]{40,}|[0-9]{1,3}(\.[0-9]{1,3}){3}")
    hits = 0
    names = sorted(os.listdir(SAMPLES))
    for n in names:
        hits += len(pat.findall(T.read_text(os.path.join(SAMPLES, n))))
    check("shipped samples hold no key-shaped text and no IPv4 address", len(names) == 15 and hits == 0)
    si = json.loads(T.read_text(os.path.join(SAMPLES, "server_info.json")))
    info = si.get("result", {}).get("info", {})
    check("shipped server_info sample has host name and keys replaced",
          (info.get("hostid"), info.get("pubkey_node"), info.get("pubkey_validator")) == ("REDACTED",) * 3)
    vi = json.loads(T.read_text(os.path.join(SAMPLES, "validator_info.json"))).get("result", {})
    check("shipped validator_info sample has every identifying value replaced",
          all(vi.get(k) == "REDACTED" for k in ("master_key", "ephemeral_key", "manifest", "domain") if k in vi)
          and vi.get("master_key") == "REDACTED")


def main():
    for t in (test_parser, test_read_only_guard, test_types_and_paths, test_shipped_samples_and_controls,
              test_extra_path_matching, test_redact_and_trim, test_cli_and_fake_live, test_shipped_samples_are_clean):
        print("## " + t.__name__)
        t()
    print("selftest: %d checks, %d passed, %d failed" % (len(PASSED) + len(FAILED), len(PASSED), len(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
