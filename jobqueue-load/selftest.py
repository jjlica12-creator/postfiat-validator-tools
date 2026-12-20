#!/usr/bin/env python3
"""Self-test for jqload.py. Runs every case in fixtures/cases.json through the real
command line (in this process) and compares exit code, overall grade, the grade of
every rule and the listed figures. Then checks the counter model against values
worked out by hand, the generated reference, the citation checker (on a stand-in
source tree built from jobs.json, with controls), the thresholds (each moved by one
in both directions must fail a case), coverage of every grade of every rule, and
that `extract` drops keys. Standard library only. Exit 0 when everything passes."""
import contextlib
import copy
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "jqload.py")
RULES = ["reply", "unknown_job_types", "over_target", "flag_matches", "waiting", "limits",
         "load_factor", "io_latency", "tx_overflow"]
LOG_RULES = ["slow_jobs", "stalls", "fee_raise_lines", "io_latency_lines"]
# every grade each rule can give; coverage requires a case for each
REACHABLE = {"reply": "OK UNKNOWN", "unknown_job_types": "OK WARN UNKNOWN", "over_target": "OK WARN UNKNOWN",
             "flag_matches": "OK WARN UNKNOWN", "waiting": "OK WARN HIGH UNKNOWN", "limits": "OK WARN UNKNOWN",
             "load_factor": "OK WARN HIGH UNKNOWN", "io_latency": "OK WARN N/A UNKNOWN",
             "tx_overflow": "OK WARN N/A UNKNOWN", "slow_jobs": "OK WARN HIGH N/A", "stalls": "OK HIGH N/A",
             "fee_raise_lines": "OK WARN N/A", "io_latency_lines": "OK WARN N/A"}
CHECKS = 0
FAILED = []


def check(ok, label):
    global CHECKS
    CHECKS += 1
    if not ok:
        FAILED.append(label)
    return ok


def load_tool():
    spec = importlib.util.spec_from_file_location("jqload_under_test", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def call(tool, argv):
    """Run the command line in this process; return (exit code, stdout). A crash is exit 'crash'."""
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = tool.main(argv)
    except SystemExit as err:
        code = err.code
    except Exception as err:  # reported as a failed check by the caller
        return "crash", "internal error: %s: %s" % (type(err).__name__, err)
    return code, out.getvalue()


def build_input(case, base):
    if "raw" in case:
        return case["raw"]
    info = copy.deepcopy(base["info"])
    if "jobs" in case:
        info["load"]["job_types"] = copy.deepcopy(case["jobs"])
    info["load"]["job_types"] += copy.deepcopy(case.get("add_jobs", []))
    if "load" in case:
        info["load"] = copy.deepcopy(case["load"])
    for key, value in case.get("set", {}).items():
        if value is None:
            info.pop(key, None)
        else:
            info[key] = value
    if case.get("wrap") == "result":
        return json.dumps({"result": {"info": info, "status": "success"}})
    if case.get("wrap") == "bare":
        return json.dumps(info)
    return json.dumps({"info": info})


def log_lines(case, prefix):
    if "log_repeat" in case:
        return [prefix + case["log_repeat"]["line"]] * case["log_repeat"]["times"]
    if "log" in case:
        return [prefix + line for line in case["log"]]
    return None


def expected_grades(case):
    has_log = "log" in case or "log_repeat" in case
    grades = {rule: "OK" for rule in RULES}
    grades.update({rule: "OK" if has_log else "N/A" for rule in LOG_RULES})
    grades.update(case["expect"].get("grades", {}))
    return grades


def run_case(tool, case, doc, tmp, data_path=None):
    """Return the list of differences between a run and the case's expectation."""
    path = os.path.join(tmp, case["name"] + ".json")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(build_input(case, doc["base"]))
    argv = ["check", path]
    lines = log_lines(case, doc["log_prefix"])
    if lines is not None:
        logpath = os.path.join(tmp, case["name"] + ".log")
        with open(logpath, "w", encoding="utf-8", newline="") as fh:
            fh.write("".join(line + "\n" for line in lines))
        argv += ["--log", logpath]
    if case.get("log_missing"):
        argv += ["--log", os.path.join(tmp, "no-such-file.log")]
    out = os.path.join(tmp, case["name"] + ".result.json")
    if os.path.exists(out):
        os.remove(out)
    argv += ["--json", out]
    if data_path:
        argv += ["--data", data_path]
    code, stdout = call(tool, argv)
    exp, diffs = case["expect"], []
    if code == "crash":
        return [stdout]
    if code != exp["exit"]:
        diffs.append("exit %s, expected %s" % (code, exp["exit"]))
    if "overall" not in exp:
        if os.path.exists(out):
            diffs.append("a result file was written")
        return diffs
    if not os.path.exists(out):
        return diffs + ["no result file"]
    with open(out, encoding="utf-8") as fh:
        result = json.load(fh)
    if result["overall"] != exp["overall"]:
        diffs.append("overall %s, expected %s" % (result["overall"], exp["overall"]))
    if ("OVERALL: %s\n" % exp["overall"]) not in stdout:
        diffs.append("report does not end with the expected overall grade")
    got = {rule["rule"]: rule["grade"] for rule in result["rules"]}
    want = expected_grades(case)
    if list(got) != RULES + LOG_RULES:
        diffs.append("rules listed: %s" % list(got))
    for rule, grade in want.items():
        if got.get(rule) != grade:
            diffs.append("%s is %s, expected %s" % (rule, got.get(rule), grade))
    for dotted, value in exp.get("figures", {}).items():
        node = result["figures"]
        for part in dotted.split("."):
            node = node.get(part, "(absent)") if isinstance(node, dict) else "(absent)"
        if node != value or type(node) is not type(value):
            diffs.append("figure %s is %r, expected %r" % (dotted, node, value))
    details = {rule["rule"]: rule["detail"] for rule in result["rules"]}
    for rule, text in exp.get("detail_has", {}).items():
        if text not in details.get(rule, ""):
            diffs.append("detail of %s lacks %r" % (rule, text))
    return diffs


def run_all(tool, doc, tmp, data_path=None):
    return {case["name"]: run_case(tool, case, doc, tmp, data_path) for case in doc["cases"]}


def coverage_gaps(cases):
    seen = set()
    for case in cases:
        if "overall" in case["expect"]:
            seen.update("%s:%s" % pair for pair in expected_grades(case).items())
    return sorted("%s:%s" % (rule, grade) for rule, grades in REACHABLE.items()
                  for grade in grades.split() if "%s:%s" % (rule, grade) not in seen)


def stand_in_tree(data, root):
    """A source tree holding exactly what jobs.json cites, each text on its cited line."""
    files = {}
    for ref in data["refs"].values():
        files.setdefault(ref["file"], {})[ref["line"]] = "    " + ref["expect"]
    for job in data["job_types"]:
        limit = "maxLimit" if job["limit"] == "max" else str(job["limit"])
        files.setdefault(data["job_types_file"], {})[job["line"]] = '        add(%s, "%s", %s, %dms, %dms);' % (
            job["enum"], job["name"], limit, job["avg_ms"], job["peak_ms"])
    for path, lines in files.items():
        full = os.path.join(root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines.get(n, "") for n in range(1, max(lines) + 1)) + "\n")


def main():
    tool = load_tool()
    with open(os.path.join(HERE, "fixtures", "cases.json"), encoding="utf-8") as fh:
        doc = json.load(fh)
    with open(os.path.join(HERE, "jobs.json"), encoding="utf-8") as fh:
        data = json.load(fh)
    tmp = tempfile.mkdtemp(prefix="jqload-selftest-")
    try:
        # 1. the cases
        names = [case["name"] for case in doc["cases"]]
        check(len(set(names)) == len(names), "case names are unique")
        for name, diffs in run_all(tool, doc, tmp).items():
            check(not diffs, "case %s: %s" % (name, "; ".join(diffs)))

        # 2. the real command line once, as a separate process
        path = os.path.join(tmp, "healthy.json")
        proc = subprocess.run([sys.executable, TOOL, "check", path], capture_output=True, text=True, timeout=60)
        check(proc.returncode == 0 and proc.stdout.endswith("OVERALL: OK\n"), "command line: healthy case as a process")
        path = os.path.join(tmp, "waiting_500.json")
        proc = subprocess.run([sys.executable, TOOL, "check", path], capture_output=True, text=True, timeout=60)
        check(proc.returncode == 2, "command line: exit 2 for a HIGH case as a process")

        # 3. the counter model against values worked out by hand
        rows = tool.model(10, 400, 12)
        check([r["per_second"] for r in rows] == [2, 4, 5, 6, 7, 7, 8, 8, 8, 9, 9, 9], "model: per_second for 10 jobs a second")
        check((rows[0]["avg_time"], rows[0]["peak_time"]) == (100, 400), "model: first second of 10 jobs of 400 ms is avg 100, peak 400")
        rows = tool.model(1, 1000, 3)
        check([(r["per_second"], r["avg_time"], r["peak_time"]) for r in rows] == [(0, 250, 1000), (0, 437, 1000), (0, 578, 1000)],
              "model: one job of 1000 ms a second gives avg 250, 437, 578 and peak 1000")
        rows = tool.model(1, 1000, 3, 1)
        check([(r["avg_time"], r["peak_time"]) for r in rows] == [(250, 1000), (0, 0), (0, 0)], "model: a single job is gone after one second")
        last = tool.model(10, 400, 120)[-1]
        check(last["per_second"] == 9 and 100 <= last["avg_time"] <= 110 and last["peak_time"] == 400,
              "model: the settled figures the reference quotes for 10 jobs a second")
        last = tool.model(1, 1000, 120)[-1]
        check(last["per_second"] == 0 and 990 <= last["avg_time"] <= 1000, "model: the settled figures the reference quotes for 1 job a second")

        # 4. the fee ladder: 256 -> 320 -> 400 -> 500 -> 625 -> 781 -> 976 -> 1220 -> 1525 -> 1906 -> 2382
        steps = [tool.fee_ladder_steps(fee, data) for fee in (256, 257, 320, 321, 976, 977, 1220, 1906, 1907)]
        check(steps == [0, 1, 1, 2, 6, 7, 7, 9, 10], "fee ladder steps: %s" % steps)

        # 5. the reference is the generated one and names every job type
        code, text = call(tool, ["reference"])
        with open(os.path.join(HERE, "REFERENCE.md"), encoding="utf-8") as fh:
            on_disk = fh.read()
        check(code == 0 and text == on_disk, "REFERENCE.md is what `jqload.py reference` prints")
        check(len(data["job_types"]) == 46 and len({j["name"] for j in data["job_types"]}) == 46, "46 distinct job types in jobs.json")
        for job in data["job_types"]:
            row = "| `%s` | %s | %d | %d |" % (job["name"], job["limit"], job["avg_ms"], job["peak_ms"])
            check(row in on_disk, "REFERENCE.md has the row %s" % row)

        # 6. the citation checker, on a stand-in tree, with controls
        tree = os.path.join(tmp, "tree")
        stand_in_tree(data, tree)
        code, text = call(tool, ["refs", tree])
        total = len(data["refs"]) + len(data["job_types"]) + 1
        check(code == 0 and text == "citations: %d compared, 0 different\n" % total, "refs: stand-in tree matches (%s)" % text.strip()[-60:])

        def refs_with(change):
            changed = copy.deepcopy(data)
            change(changed)
            alt = os.path.join(tmp, "alt.json")
            with open(alt, "w", encoding="utf-8") as fh:
                json.dump(changed, fh)
            return call(tool, ["refs", tree, "--data", alt])

        code, text = refs_with(lambda d: d["refs"]["slow_log"].update(line=d["refs"]["slow_log"]["line"] + 1))
        check(code == 1 and text.startswith("DIFFERENT: slow_log:") and text.endswith("%d compared, 1 different\n" % total),
              "refs control: a citation moved by one line is reported")
        code, text = refs_with(lambda d: d["refs"]["fee_normal"].update(expect="255;"))
        check(code == 1 and text.startswith("DIFFERENT: fee_normal:"), "refs control: a changed expected text is reported")
        code, text = refs_with(lambda d: d["refs"]["slow_log"].update(line=99999))
        check(code == 1 and "(no such line)" in text, "refs control: a line past the end of the file is reported")
        for field, value in (("limit", 4), ("avg_ms", 1), ("peak_ms", 1), ("enum", "jtOTHER"), ("line", 1)):
            code, text = refs_with(lambda d, f=field, v=value: d["job_types"][9].update({f: v}))
            check(code == 1 and text.startswith("DIFFERENT: job type ledgerData:") and "1 different" in text,
                  "refs control: ledgerData with another %s is reported" % field)
        code, text = refs_with(lambda d: d["job_types"].pop(9))
        check(code == 1 and "in the source but not in the reference: ledgerData\n" in text and "%d compared, 1 different" % (total - 1) in text,
              "refs control: a job type missing from the reference is reported")
        code, text = refs_with(lambda d: d["job_types"].append(dict(d["job_types"][9], name="inventedJob")))
        check(code == 1 and text.startswith("DIFFERENT: job type inventedJob: source has None"), "refs control: a job type the source lacks is reported")

        # 7. each threshold moved by one, in both directions, must fail at least one case
        for key in sorted(data["limits"]):
            for delta in (1, -1):
                changed = copy.deepcopy(data)
                changed["limits"][key] += delta
                alt = os.path.join(tmp, "limits.json")
                with open(alt, "w", encoding="utf-8") as fh:
                    json.dump(changed, fh)
                failing = [name for name, diffs in run_all(tool, doc, tmp, alt).items() if diffs]
                check(len(failing) >= 1, "threshold %s %+d must fail a case (failed: %s)" % (key, delta, failing[:3]))

        # 8. every grade of every rule has a case; control: taking cases away is reported
        gaps = coverage_gaps(doc["cases"])
        check(gaps == [], "coverage: no case for %s" % gaps)
        without = [c for c in doc["cases"] if expected_grades(c).get("waiting") != "HIGH" or "overall" not in c["expect"]]
        check(coverage_gaps(without) == ["waiting:HIGH"], "coverage control: without the waiting HIGH cases the gap is reported")
        without = [c for c in doc["cases"] if c["name"] != "log_fee_raise"]
        check(coverage_gaps(without) == ["fee_raise_lines:WARN"], "coverage control: without log_fee_raise the gap is reported")

        # 9. extract keeps the load fields and drops everything else
        raw = {"result": {"info": dict(doc["base"]["info"], pubkey_node="n9EXAMPLEKEY", pubkey_validator="nHEXAMPLEKEY",
                                       hostid="example-host", validation_quorum=17, peers=20)}}
        path = os.path.join(tmp, "raw.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(raw, fh)
        code, text = call(tool, ["extract", path])
        kept = json.loads(text)["info"] if code == 0 else {}
        check(sorted(kept) == ["build_version", "io_latency_ms", "jq_trans_overflow", "load", "load_factor", "server_state"],
              "extract keeps only the listed fields: %s" % sorted(kept))
        check(kept.get("load") == doc["base"]["info"]["load"], "extract keeps the load section unchanged")
        extracted = os.path.join(tmp, "extracted.json")
        with open(extracted, "w", encoding="utf-8") as fh:
            fh.write(text)
        code, _ = call(tool, ["check", extracted])
        check(code == 0, "the extract of a healthy reply checks as OK")

        # 10. three real slow-job lines from a validator's log (10:21:08 UTC on 2026-12-20): all between 0.5 and 1 s
        healthy = os.path.join(tmp, "healthy.json")
        out = os.path.join(tmp, "real.result.json")
        code, _ = call(tool, ["check", healthy, "--log", os.path.join(HERE, "fixtures", "real_slow_lines.log"), "--json", out])
        with open(out, encoding="utf-8") as fh:
            log = json.load(fh)["figures"]["log"]
        check(code == 0 and (log["lines"], log["slow_nfo"], log["slow_wrn"], log["slow_worst_ms"], log["slow_worst_job"]) == (3, 3, 0, 833, "sweep")
              and log["slow_by_job"] == {"NetOPs.heartbeat": 1, "recvPropose->checkPropose": 1, "sweep": 1},
              "real slow-job lines: 3 NFO lines, slowest sweep at 833 ms, grade OK")
    finally:
        if os.path.basename(tmp).startswith("jqload-selftest-"):
            shutil.rmtree(tmp, ignore_errors=True)
    for label in FAILED:
        print("FAILED: " + label)
    print("self-test: %d cases, %d checks, %d failed" % (len(doc["cases"]), CHECKS, len(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
