#!/usr/bin/env python3
"""Self-test for ledgerhdr.py. Every case in fixtures/cases.json is a complete input
file under fixtures/cases/; the checker is run on it and its exit code, overall
grade, the grade and the four counts of every rule, the list of flagged ledgers and
the listed figures are compared with the case. Further checks cover the other
commands. Standard library only. Exit 0 when everything passes.
Usage: selftest.py [-q]"""
import contextlib
import io
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ledgerhdr  # noqa: E402

CHECKS = 0
FAILED = []


def check(ok, label):
    global CHECKS
    CHECKS += 1
    if not ok:
        FAILED.append(label)
    return ok


def run(args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = ledgerhdr.main(args)
        except Exception as exc:  # an internal error is a failed check, not a crash of the self-test
            code, _ = "internal error: %r" % exc, err.write(repr(exc))
    return code, out.getvalue(), err.getvalue()


def run_case(case, tmp):
    name = case["name"]
    path = os.path.join(HERE, case["file"])
    out = os.path.join(tmp, name + ".json")
    code, stdout, stderr = run(["check", path, "--json", out])
    before = len(FAILED)
    check(code == case["exit"], "%s: exit %r, expected %d" % (name, code, case["exit"]))
    if case["exit"] == 3:
        check(case["stderr"] in stderr, "%s: stderr %r lacks %r" % (name, stderr.strip(), case["stderr"]))
        check(stdout == "" and not os.path.exists(out), "%s: output written for unreadable input" % name)
        return len(FAILED) == before, "stderr: " + case["stderr"]
    result = {}
    if os.path.exists(out):
        with open(out, encoding="utf-8") as fh:
            result = json.load(fh)
    check(result.get("overall") == case["overall"], "%s: overall %r" % (name, result.get("overall")))
    check(("OVERALL: %s (exit %d)" % (case["overall"], case["exit"])) in stdout, "%s: OVERALL line" % name)
    for rule in ledgerhdr.RULES:
        got = result.get("rules", {}).get(rule, {})
        want_grade = case["grades"].get(rule, "OK")
        check(got.get("grade") == want_grade, "%s: %s grade %r, expected %s" % (name, rule, got.get("grade"), want_grade))
        check(("[%-4s] %-17s " % (want_grade, rule)) in stdout, "%s: report line of %s" % (name, rule))
        counts = [got.get(k) for k in ("checked", "failed", "warned", "not_checked")]
        check(counts == case["counts"][rule], "%s: %s counts %r, expected %r" % (name, rule, counts, case["counts"][rule]))
    flagged = [[f["ledger_index"], f["rule"]] for f in result.get("failures", [])]
    check(flagged == case["failures"], "%s: flagged %r, expected %r" % (name, flagged, case["failures"]))
    check(result.get("failures_total") == len(case["failures"]), "%s: failures_total" % name)
    for key, want in case["figures"].items():
        got = result.get("figures", {}).get(key, "absent")
        check(got == want, "%s: figure %s is %r, expected %r" % (name, key, got, want))
    nonok = ",".join("%s=%s" % kv for kv in sorted(case["grades"].items())) or "all rules OK"
    return len(FAILED) == before, "exit %d %s" % (case["exit"], nonok)


def other_commands(tmp):
    real = os.path.join(HERE, "fixtures", "cases", "real_40_ok.jsonl")
    code, small, _ = run(["extract", real])
    check(code == 0 and small.count("\n") == 40, "extract: 40 lines")
    path = os.path.join(tmp, "extracted.jsonl")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(small)
    a, b = os.path.join(tmp, "a.json"), os.path.join(tmp, "b.json")
    check(run(["check", real, "--json", a])[0] == 0 and run(["check", path, "--json", b])[0] == 0, "extract: both check runs exit 0")
    with open(a, encoding="utf-8") as fa, open(b, encoding="utf-8") as fb:
        check(fa.read() == fb.read(), "extract: the extracted file gives the same result as the raw replies")
    first = json.loads(small.split("\n")[0])
    check(sorted(first) == ["account_hash", "close_flags", "close_time", "close_time_human", "close_time_iso",
                            "close_time_resolution", "closed", "ledger_hash", "ledger_index", "parent_close_time",
                            "parent_hash", "total_coins", "transaction_hash", "validated"], "extract: field list")
    gap = os.path.join(HERE, "fixtures", "cases", "syn_unavailable.jsonl")
    code, text, _ = run(["extract", gap])
    check(code == 0 and text.count('"error"') == 4 and text.count("\n") == 28, "extract: error replies are kept")

    code, text, _ = run(["hash", real])
    rows = text.strip().split("\n")
    check(code == 0 and len(rows) == 40 and all(r.endswith(" MATCH") for r in rows), "hash: 40 MATCH lines")
    with open(real, encoding="utf-8") as fh:
        reported = [json.loads(x)["result"]["ledger_hash"] for x in fh if x.startswith("{")]
    check([r.split()[1] for r in rows] == reported, "hash: printed hashes equal the node's")
    code, text, _ = run(["hash", os.path.join(HERE, "fixtures", "cases", "real_tamper_account_hash.jsonl")])
    check(code == 0 and text.count(" MISMATCH") == 1 and text.count(" MATCH") == 39, "hash: one MISMATCH on a tampered file")

    code, text, _ = run(["doc", "--check"])
    check(code == 0 and "matches" in text, "doc --check: REFERENCE.md matches fields.json")
    data = ledgerhdr.load_data()
    doc = ledgerhdr.make_doc(data, None)
    for f in data["fields"]:
        check("### `%s`" % f["name"] in doc, "doc: section for %s" % f["name"])
    for r in data["rules"]:
        check("| `%s` |" % r["id"] in doc, "doc: rule row for %s" % r["id"])
    check([r["id"] for r in data["rules"]] == ledgerhdr.RULES, "data: the rules in fields.json are the checker's rules, in order")
    check(set(ledgerhdr.LABELS) == set(ledgerhdr.RULES), "report: a label for every rule")
    example = ledgerhdr.parse_line(dict(data["example"]), 0)[1]
    check(len(ledgerhdr.header_bytes(example, data)) == 122, "hash: 122 bytes are hashed")
    check(ledgerhdr.ledger_hash(example, data) == example["ledger_hash"] and example["ledger_hash"] in doc,
          "doc: the worked example hashes to its ledger_hash")
    check(sum(f["bytes"] for f in ledgerhdr.hashed_fields(data)) == 118 and
          [f["hash_order"] for f in ledgerhdr.hashed_fields(data)] == list(range(1, 10)), "data: nine hashed fields, 118 bytes")
    broken = json.loads(json.dumps(data))
    broken["example"]["close_flags"] = 1
    try:
        ledgerhdr.make_doc(broken, None)
        check(False, "doc: a wrong example must stop the generator")
    except ledgerhdr.BadInput:
        check(True, "")
    check(ledgerhdr.time_strings(0, data["constants"]) == ("2000-Jan-01 00:00:00.000000000 UTC", "2000-01-01T00:00:00Z"),
          "time: second 0 is 2000-01-01")
    check(ledgerhdr.seq_ranges([1, 2, 3, 7, 9, 10]) == "1-3, 7, 9-10" and ledgerhdr.seq_ranges([]) == "", "ranges text")

    many = os.path.join(tmp, "many.jsonl")
    with open(os.path.join(HERE, "fixtures", "cases", "real_40_ok.jsonl"), encoding="utf-8") as fh:
        lines = [json.loads(x) for x in fh if x.startswith("{")]
    for item in lines[5:30]:
        item["result"]["ledger"]["account_hash"] = "F" * 64
    with open(many, "w", encoding="utf-8") as fh:
        fh.write("\n".join(json.dumps(x) for x in lines) + "\n")
    out = os.path.join(tmp, "many.json")
    code, text, _ = run(["check", many, "--json", out])
    with open(out, encoding="utf-8") as fh:
        res = json.load(fh)
    check(code == 2 and res["failures_total"] == 25 and len(res["failures"]) == 20 and "... 5 more not listed" in text,
          "report: 25 failures, 20 listed, 5 summarised")

    check(run([])[0] == 3, "usage: no command exits 3")
    check(run(["nonsense"])[0] == 3, "usage: unknown command exits 3")
    code, _, err = run(["check", os.path.join(tmp, "does-not-exist.jsonl")])
    check(code == 3 and "cannot read" in err, "usage: a missing file exits 3")

    src = os.path.join(tmp, "src")
    refs = data["refs"]
    for ref in refs.values():
        p = os.path.join(src, ref["file"])
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "a", encoding="utf-8"):
            pass
    by_file = {}
    for ref in refs.values():
        by_file.setdefault(ref["file"], {})[ref["line"]] = ref["expect"]
    for name, rows in by_file.items():
        with open(os.path.join(src, name), "w", encoding="utf-8") as fh:
            fh.write("\n".join("    " + rows.get(n, "") for n in range(1, max(rows) + 1)) + "\n")
    code, text, _ = run(["refs", "--source", src])
    check(code == 0 and ("matching the source: %d, not matching: 0" % len(refs)) in text, "refs: all match a source built from the citations")
    victim = sorted(by_file)[0]
    with open(os.path.join(src, victim), encoding="utf-8") as fh:
        rows = fh.read().split("\n")
    rows.insert(0, "// one more line at the top")
    with open(os.path.join(src, victim), "w", encoding="utf-8") as fh:
        fh.write("\n".join(rows))
    code, text, _ = run(["refs", "--source", src])
    check(code == 1 and "DIFFERS" in text, "refs: a shifted source file is reported")
    os.remove(os.path.join(src, victim))
    code, text, _ = run(["refs", "--source", src])
    check(code == 1 and "MISSING" in text, "refs: a missing source file is reported")


def main():
    quiet = "-q" in sys.argv[1:]
    with open(os.path.join(HERE, "fixtures", "cases.json"), encoding="utf-8") as fh:
        cases = json.load(fh)
    passed = 0
    with tempfile.TemporaryDirectory() as tmp:
        for case in cases:
            ok, note = run_case(case, tmp)
            passed += ok
            if not quiet:
                print("%s %-30s %s" % ("PASS" if ok else "FAIL", case["name"], note))
        on_disk = sorted(os.listdir(os.path.join(HERE, "fixtures", "cases")))
        check(on_disk == sorted(c["name"] + ".jsonl" for c in cases), "every file under fixtures/cases is a case and the other way round")
        try:
            other_commands(tmp)
        except Exception as exc:  # a tool broken badly enough to stop these checks is a failed check
            check(False, "the checks of the other commands stopped: %r" % exc)
    for label in FAILED:
        print("FAILED CHECK: " + label)
    print("self-test: %d cases, %d passed; %d checks, %d failed" % (len(cases), passed, CHECKS, len(FAILED)))
    return 0 if not FAILED else 1


if __name__ == "__main__":
    sys.exit(main())
