#!/usr/bin/env python3
"""Self-test for statecheck.py. Runs the real command line on every case in
fixtures/cases.json and compares exit code, overall grade, the grade of every
rule and the listed figures. Standard library only. Exit 0 when everything passes."""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "statecheck.py")
CHECKS = 0
FAILED = []


def check(ok, label):
    global CHECKS
    CHECKS += 1
    if not ok:
        FAILED.append(label)
    return ok


def run(args, stdin=None):
    proc = subprocess.run([sys.executable, TOOL] + args, input=stdin,
                          capture_output=True, text=True, timeout=60)
    return proc.returncode, proc.stdout, proc.stderr


def run_case(case, tmp):
    """Run one case; return (exit code, stdout, stderr, result dict or None)."""
    path = os.path.join(tmp, case["name"] + ".json")
    if "raw" in case:
        text = case["raw"]
    else:
        doc = case["input"]
        if case.get("wrap") == "result":
            doc = {"result": {"info": doc, "status": "success"}}
        text = json.dumps(doc)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    args = ["check", path] + case.get("args", [])
    if "log" in case:
        logpath = os.path.join(tmp, case["name"] + ".log")
        with open(logpath, "w", encoding="utf-8") as fh:
            fh.write("\n".join(case["log"]) + "\n")
        args += ["--log", logpath]
    out = os.path.join(tmp, case["name"] + ".result.json")
    code, stdout, stderr = run(args + ["--json", out])
    result = None
    if os.path.exists(out):
        with open(out, encoding="utf-8") as fh:
            result = json.load(fh)
    return code, stdout, stderr, result


def compare(case, code, stdout, result):
    """Return a list of differences between a run and the case's expectation."""
    exp = case["expect"]
    diffs = []
    if code != exp["exit"]:
        diffs.append("exit %s, expected %s" % (code, exp["exit"]))
    if "overall" not in exp:
        return diffs
    if result is None:
        return diffs + ["no result file"]
    if result["overall"] != exp["overall"]:
        diffs.append("overall %s, expected %s" % (result["overall"], exp["overall"]))
    if ("OVERALL: %s" % exp["overall"]) not in stdout.split("\n"):
        diffs.append("printed overall line differs")
    got = [r["grade"] for r in result["rules"]]
    if got != exp["grades"]:
        diffs.append("grades %s, expected %s" % (got, exp["grades"]))
    for rule in result["rules"]:
        line = "[%-7s] %-24s %s" % (rule["grade"], rule["id"], rule["detail"])
        if line not in stdout.split("\n"):
            diffs.append("rule %s is not printed as graded" % rule["id"])
    for key, want in exp.get("figures", {}).items():
        have = result["figures"].get(key, "<absent>")
        if have != want:
            diffs.append("figure %s is %r, expected %r" % (key, have, want))
    for key, want in exp.get("log", {}).items():
        have = (result["figures"].get("log") or {}).get(key, "<absent>")
        if have != want:
            diffs.append("log figure %s is %r, expected %r" % (key, have, want))
    return diffs


def coverage_gaps(data, cases, order):
    """Grades a rule can have (from states.json) that no case expects."""
    seen = {}
    for case in cases:
        grades = case["expect"].get("grades", [])
        ids = list(order) + (["proposing_exits_in_log"] if "log" in case else [])
        for rid, grade in zip(ids, grades):
            seen.setdefault(rid, set()).add(grade)
    gaps = []
    for rule in data["rules"]:
        for key, grade in (("ok", "OK"), ("warn", "WARN"), ("fail", "FAIL"), ("unknown", "UNKNOWN")):
            if rule[key] and grade not in seen.get(rule["id"], set()):
                gaps.append("%s never graded %s" % (rule["id"], grade))
    return gaps


def main():
    with open(os.path.join(HERE, "fixtures", "cases.json"), encoding="utf-8") as fh:
        spec = json.load(fh)
    with open(os.path.join(HERE, "states.json"), encoding="utf-8") as fh:
        data = json.load(fh)
    cases, order = spec["cases"], spec["rule_order"]
    tmp = tempfile.mkdtemp(prefix="statecheck-selftest-")
    try:
        names = [c["name"] for c in cases]
        check(len(names) == len(set(names)), "case names are unique")
        check(order == [r["id"] for r in data["rules"]][:len(order)], "rule order matches states.json")
        runs = {}
        for case in cases:
            code, stdout, stderr, result = run_case(case, tmp)
            runs[case["name"]] = (code, stdout, stderr, result)
            diffs = compare(case, code, stdout, result)
            before = len(FAILED)
            check(not diffs, "case %s: %s" % (case["name"], "; ".join(diffs)))
            check(code != 70 and "Traceback" not in stderr, "case %s: internal error: %s" % (case["name"], stderr.strip()[-200:]))
            for hidden in case.get("must_not_print", []):
                check(hidden not in stdout and hidden not in stderr and hidden not in json.dumps(result),
                      "case %s: a key reached the output" % case["name"])
            exp = case["expect"]
            print("%s %-30s exit=%s overall=%s grades=%s%s" % (
                "PASS" if len(FAILED) == before else "FAIL", case["name"], exp["exit"], exp.get("overall", "-"),
                ",".join(exp.get("grades", [])) or "-",
                " args=%s" % " ".join(case["args"]) if case.get("args") else ""))

        # the reference on disk is what the data file generates
        code, stdout, _ = run(["reference"])
        with open(os.path.join(HERE, "REFERENCE.md"), encoding="utf-8") as fh:
            check(code == 0 and fh.read() == stdout, "REFERENCE.md equals the output of 'reference'")
        # every limit is named in a rule and every placeholder resolves
        text = " ".join(r[k] for r in data["rules"] for k in ("ok", "warn", "fail", "unknown"))
        for name in data["limits"]:
            check("{%s}" % name in text, "limit %s is named in a rule" % name)
        try:
            text.format(**data["limits"])
            check(True, "placeholders resolve")
        except KeyError as exc:
            check(False, "placeholder %s has no limit" % exc)
        # states: the five modes in the node's order, then the two labels
        check([s["name"] for s in data["states"] if s["kind"] == "mode"] ==
              ["disconnected", "connected", "syncing", "tracking", "full"], "five modes in order")
        check(sorted(s["name"] for s in data["states"] if s["kind"] == "label") == ["proposing", "validating"], "two labels")
        for group in ("states", "transitions"):
            for item in data[group]:
                check(bool(item["refs"]) and all(r in data["refs"] for r in item["refs"]),
                      "%s entry %s cites defined source lines" % (group, item.get("name", item.get("to"))))
        # every grade a rule can have is expected by at least one case
        gaps = coverage_gaps(data, cases, order)
        check(not gaps, "coverage: %s" % "; ".join(gaps))
        # control: without its only FAIL case the coverage check must name exactly that gap
        fewer = [c for c in cases if c["name"] != "log_six_bow_outs"]
        check(coverage_gaps(data, fewer, order) == ["proposing_exits_in_log never graded FAIL"],
              "control: coverage check reports a removed case")
        # control: a wrong expectation must be reported by compare()
        base = next(c for c in cases if c["name"] == "healthy_proposing")
        code, stdout, _, result = runs["healthy_proposing"]
        check(compare(base, code, stdout, result) == [], "control: the unchanged expectation gives no difference")
        for label, patch, count in (("grade", {"grades": ["OK", "WARN", "OK", "OK", "OK", "OK", "OK"]}, 1),
                                    ("exit", {"exit": 1}, 1),
                                    ("overall", {"overall": "WARN"}, 2),  # the result file and the printed line
                                    ("figure", {"figures": {"full_exits": 1}}, 1)):
            wrong = dict(base, expect=dict(base["expect"], **patch))
            check(len(compare(wrong, code, stdout, result)) == count, "control: a wrong %s expectation is reported" % label)
        # extract keeps only the fields the checker reads
        keyed = next(c for c in cases if c["name"] == "with_keys")
        code, stdout, _ = run(["extract", "-"], stdin=json.dumps({"result": {"info": keyed["input"]}}))
        kept = json.loads(stdout)["info"] if code == 0 else {}
        check(code == 0 and sorted(kept) == ["initial_sync_duration_us", "server_state", "server_state_duration_us",
                                              "state_accounting", "uptime"], "extract keeps only the listed fields")
        check(all(s not in stdout for s in keyed["must_not_print"]), "extract drops key fields")
        code2, out2, _ = run(["check", "-"], stdin=stdout)
        check(code2 == 0 and out2 == runs["with_keys"][1], "check gives the same report on the extract")
        # usage errors
        check(run([])[0] == 4, "no command is exit 4")
        check(run(["check", os.path.join(tmp, "does-not-exist.json")])[0] == 4, "a missing file is exit 4")
        good = os.path.join(tmp, "healthy_proposing.json")
        check(run(["check", good, "--log", os.path.join(tmp, "does-not-exist.log")])[0] == 4, "a missing log is exit 4")
        check(run(["check", good, "--role", "other"])[0] == 4, "an unknown role is exit 4")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for label in FAILED:
        print("FAILED: %s" % label)
    print("selftest: %d cases, %d checks, %d failed" % (len(cases), CHECKS, len(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
