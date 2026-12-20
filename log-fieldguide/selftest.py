#!/usr/bin/env python3
"""Self-test for logguide.py. Runs the real command line on the files in
fixtures/ and compares every figure with fixtures/cases.json, then checks the
data file, the generated guide, masking and error handling.
Exit 0 when every check passes, 1 otherwise."""
import json
import os
import shlex
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import logguide  # noqa: E402

TOOL = os.path.join(HERE, "logguide.py")
FIX = os.path.join(HERE, "fixtures")
results = []


def record(name, problems, detail=""):
    ok = not problems
    results.append(ok)
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, ("  " + detail) if detail else ""))
    for p in problems:
        print("      - " + p)


def run(args, stdin=None):
    p = subprocess.run([sys.executable, TOOL] + args, input=stdin,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return p.returncode, p.stdout.decode(), p.stderr.decode()


def run_check(path, args, tmp, stdin=None):
    out = os.path.join(tmp, "r.json")
    if os.path.exists(out):
        os.remove(out)
    rc, text, err = run(["check", path, "--json", out] + args, stdin)
    res = json.load(open(out)) if os.path.exists(out) else None
    return rc, res, text, err


def file_case(case, data, tmp):
    problems = []
    rc, res, _, err = run_check(os.path.join(FIX, case["file"]), case["args"], tmp)
    if res is None:
        return ["no result written (exit %s, %s)" % (rc, err.strip())], ""
    def eq(label, got, want):
        if got != want:
            problems.append("%s: got %r, expected %r" % (label, got, want))
    eq("exit", rc, case["exit"])
    eq("overall", res["overall"], case["overall"])
    eq("lines [total, parsed, unparsed, matched, undocumented]",
       [res["lines_total"], res["lines_parsed"], res["lines_unparsed"],
        res["lines_matched"], res["lines_undocumented"]], case["lines"])
    eq("ledgers", res["ledgers"], case["ledgers"])
    eq("coverage_pct", res["coverage_pct"], case["coverage_pct"])
    rows = {r["id"]: r for r in res["types"]}
    want_not_ok = []
    for t in data["types"]:
        tid = t["id"]
        eq("count " + tid, rows[tid]["count"], case["counts"].get(tid, 0))
        if t["per_ledger"] is None:
            want = "NO_EXPECTATION"
        else:
            want = case["grades"].get(tid, case["default_grade"])
        eq("grade " + tid, rows[tid]["grade"], want)
        if want in ("LOW", "HIGH", "ABSENT"):
            want_not_ok.append(tid)
    eq("not_ok", res["not_ok"], want_not_ok)
    eq("top_undocumented", [[u["count"], u["template"]] for u in res["top_undocumented"]],
       case["top_undocumented"])
    detail = "exit=%d overall=%s lines=%s ledgers=%d coverage=%s not_default=%s" % (
        rc, res["overall"], case["lines"], res["ledgers"], res["coverage_pct"],
        json.dumps(case["grades"], sort_keys=True))
    return problems, detail


def main():
    data = logguide.load_types(os.path.join(HERE, "types.json"))
    cases = json.load(open(os.path.join(FIX, "cases.json")))["cases"]
    with tempfile.TemporaryDirectory() as tmp:
        for case in cases:
            try:
                problems, detail = file_case(case, data, tmp)
            except Exception as exc:  # a crash is a failed case, not a traceback
                problems, detail = ["crashed: %r" % exc], ""
            record("case " + case["name"], problems, detail)

        # the comparison itself must notice a wrong expectation
        problems = []
        import copy
        base = cases[0]
        for label, change in (
                ("count", lambda c: c["counts"].__setitem__("cnf_val", 3)),
                ("grade", lambda c: c["grades"].__setitem__("heartbeat", "LOW")),
                ("exit", lambda c: c.__setitem__("exit", 1)),
                ("lines", lambda c: c.__setitem__("lines", [62, 62, 0, 61, 1]))):
            wrong = copy.deepcopy(base)
            change(wrong)
            found, _ = file_case(wrong, data, tmp)
            if not found:
                problems.append("a wrong expected %s was not reported" % label)
        record("control: a wrong expected count, grade, exit code or line total is reported", problems)

        # data file: every example belongs to its own type and to no other
        problems = []
        for t in data["types"]:
            hits = [o["id"] for o in data["types"]
                    if o["partition"] == t["partition"] and o["severity"] == t["severity"]
                    and o["_rx"].match(t["example"])]
            if hits != [t["id"]]:
                problems.append("example of %s matches %s" % (t["id"], hits))
        record("data: each of the %d examples matches its own type only" % len(data["types"]), problems)

        # the guide on disk is the one the data file generates
        problems = []
        with open(os.path.join(HERE, "GUIDE.md"), encoding="utf-8") as fh:
            on_disk = fh.read()
        if on_disk != logguide.guide(data):
            problems.append("GUIDE.md differs from the output of `logguide.py guide`")
        missing = [t["id"] for t in data["types"] if ("### %s\n" % t["id"]) not in on_disk]
        if missing:
            problems.append("types without a section: %s" % missing)
        record("guide: GUIDE.md equals the generated text and has a section per type", problems)

        # masking: key, account and address never reach the report or the excerpt
        problems = []
        key = "n" + "H" * 51
        acct = "r" + "K" * 33
        ip = ".".join(["10", "11", "12", "13"])
        ts = "2026-Jan-01 00:00:09.000000001 UTC "
        with open(os.path.join(FIX, "healthy_two_rounds.log")) as fh:
            healthy = fh.read()
        extra = (ts + "Peer:WRN [9] brand new complaint about %s (%s) at %s:2559\n" % (key, acct, ip)
                 + ts + "Validations:NFO RCLValidations: Recording vote with master key: %s -> Account: %s\n" % (key, acct))
        probe = os.path.join(tmp, "probe.log")
        with open(probe, "w") as fh:
            fh.write(healthy + extra)
        rc, res, text, _ = run_check(probe, ["--min-ledgers", "1"], tmp)
        blob = json.dumps(res) + text
        for label, value in (("key", key), ("account", acct), ("address", ip)):
            if value in blob:
                problems.append("%s leaked into the check output" % label)
        want_t = "Peer:WRN [<N>] brand new complaint about <KEY> (<ACCOUNT>) at <IP>:<N>"
        got_t = res["top_undocumented"][0]["template"] if res and res["top_undocumented"] else None
        if got_t != want_t:
            problems.append("template: got %r, expected %r" % (got_t, want_t))
        if res and res["lines_matched"] != 63:
            problems.append("the vote line with a full-length key was not matched (matched=%s)" % res["lines_matched"])
        with open(probe, "a") as fh:  # give the excerpt a second round start so it has lines to print
            fh.write(ts + "NetworkOPs:NFO Consensus time for #1000004 with LCL " + "C3" * 32 + "\n")
        rc2, ex, _ = run(["excerpt", probe, "--rounds", "3"])
        if key in ex or acct in ex or ip in ex:
            problems.append("key, account or address leaked into the excerpt")
        if ex.count("<KEY>") != 2 or ex.count("<ACCOUNT>") != 2 or ex.count("<IP>") != 1:
            problems.append("excerpt masks: KEY=%d ACCOUNT=%d IP=%d, expected 2, 2, 1" % (
                ex.count("<KEY>"), ex.count("<ACCOUNT>"), ex.count("<IP>")))
        record("masking: key, account and address are replaced in report, JSON and excerpt", problems)

        # excerpt of the healthy file: round 1 start to round 2 start, and it checks clean
        problems = []
        rc, ex, _ = run(["excerpt", os.path.join(FIX, "healthy_two_rounds.log"), "--rounds", "1"])
        n = len(ex.splitlines())
        if n != 31:
            problems.append("excerpt has %d lines, expected 31" % n)
        record("excerpt: one round of the healthy file is 31 lines", problems)

        # standard input gives the same result as a file
        problems = []
        path = os.path.join(FIX, "excess_disputes.log")
        rc_a, res_a, _, _ = run_check(path, ["--min-ledgers", "1"], tmp)
        with open(path, "rb") as fh:
            rc_b, res_b, _, _ = run_check("-", ["--min-ledgers", "1"], tmp, stdin=fh.read())
        if rc_a != rc_b or res_a != res_b:
            problems.append("results differ (exit %s and %s)" % (rc_a, rc_b))
        record("stdin: reading from standard input gives the same result", problems)

        # error handling
        problems = []
        bad = os.path.join(tmp, "bad.json")
        raw = json.load(open(os.path.join(HERE, "types.json")))
        raw["types"][0]["per_ledger"] = [5, 2]
        json.dump(raw, open(bad, "w"))
        rc, _, err = run(["check", os.path.join(FIX, "healthy_two_rounds.log"), "--types", bad])
        if rc != 3 or "per_ledger" not in err:
            problems.append("bad range: exit %s, message %r" % (rc, err.strip()))
        raw = json.load(open(os.path.join(HERE, "types.json")))
        raw["types"][1]["id"] = raw["types"][0]["id"]
        json.dump(raw, open(bad, "w"))
        rc, _, err = run(["check", os.path.join(FIX, "healthy_two_rounds.log"), "--types", bad])
        if rc != 3 or "duplicate" not in err:
            problems.append("duplicate id: exit %s, message %r" % (rc, err.strip()))
        rc, _, err = run(["check", os.path.join(tmp, "does-not-exist.log")])
        if rc != 3 or "cannot read log" not in err:
            problems.append("missing log: exit %s, message %r" % (rc, err.strip()))
        record("errors: a bad range, a duplicate id and a missing log give exit 3 with a message", problems)

    passed = sum(1 for r in results if r)
    print("selftest: %d of %d checks passed" % (passed, len(results)))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
