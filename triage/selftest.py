#!/usr/bin/env python3
"""selftest.py - tests for run_selftests.py. Offline; builds small made-up repos in a
temp folder and runs the runner on them. Exit 0 when every check passes, 1 otherwise.

Usage: python3 selftest.py
PF_TRIAGE_REPO=<repo root> can point the "real repo" checks at another checkout
(mutants.py uses it)."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, HERE)
import run_selftests as R  # noqa: E402

REPO = os.environ.get("PF_TRIAGE_REPO") or os.path.dirname(HERE)
RUNNER = os.path.join(HERE, "run_selftests.py")
passed = failed = 0


def check(name, got, want):
    global passed, failed
    if got == want:
        passed += 1
        print("PASS %s" % name)
    else:
        failed += 1
        print("FAIL %s\n       got  %r\n       want %r" % (name, got, want))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


PRIVATE_TMP = None    # set below: the runner's temp folders are made here, so leftovers can be seen


def runner(*args):
    env = dict(os.environ)
    if PRIVATE_TMP:
        env["TMPDIR"] = PRIVATE_TMP
    p = subprocess.run([sys.executable, RUNNER] + list(args), stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=120, env=env)
    return p.returncode, p.stdout.decode()


def raises(fn, *args):
    try:
        fn(*args)
    except R.InputError as e:
        return str(e)
    return None


# ------------------------------------------------------------ 1. reading output
SUMMARY_CASES = [
    ("13/13 cases passed", (13, 0)),
    ("SELFTEST PASS: 21/21 cases ok", (21, 0)),
    ("SELFTEST PASS: 56 of 56 passed", (56, 0)),
    ("selftest: 64 checks, 0 failed, tool 1.0.0 -> OK", (64, 0)),
    ("selftest: 181 assertions, 181 ok, 0 failed (48 fixtures, 32 unit checks)", (181, 0)),
    ("RESULT: 44 passed, 0 failed, 0 skipped", (44, 0)),
    ("selftest: 128 checks, 128 passed, 0 failed", (128, 0)),
    ("selftest: 282 passed, 0 failed", (282, 0)),
    ("selftest: 32 cases, 0 failed", (32, 0)),
    ("SELFTEST PASS 15/15", (15, 0)),
    ("selftest: 35/35 cases passed overall=PASS", (35, 0)),
    ("selftest: 6 checks passed", (6, 0)),
    ("self-test: 29/29 passed", (29, 0)),
    ("SELF-TEST PASS (11 checks)", (11, 0)),
    ("selftest: 23 cases, 0 failed -> PASS", (23, 0)),
    ("selftest: 9 checks, 2 failed", (9, 2)),
    ("7/9 cases passed", (9, 2)),
    ("5 of 8 passed", (8, 3)),
    ("3 passed, 4 failed", (7, 4)),
    ("selftest: PASS", None),
    ("self-test: PASS (0 failed)", None),
    ("  [PASS] 12 peers in one /24 -> WARN: got WARN", None),
    ("rate 3/4 of the limit", None),
    ("ratio 1/2/3 passed", None),
    ("", None),
]
for line, want in SUMMARY_CASES:
    check("summary line %r" % line, R.parse_summary_line(line), want)

c = R.parse_counts("ok a\nok b\nselftest: 2 checks, 0 failed\n")
check("counts: summary line wins", (c["tests_run"], c["tests_failed"], c["count_source"]),
      (2, 0, "summary_line"))
check("counts: summary line text kept", c["summary_line"], "selftest: 2 checks, 0 failed")
c = R.parse_counts("ok a\n[PASS] b\nPASS c\nCASE PASS d\nselftest: PASS\n")
check("counts: marker lines counted when there is no summary",
      (c["tests_run"], c["tests_failed"], c["count_source"]), (4, 0, "counted_lines"))
c = R.parse_counts("ok a\n[FAIL] b\nFAIL c\nnot ok d\nCASE FAIL e\ndone\n")
check("counts: fail markers counted", (c["tests_run"], c["tests_failed"]), (5, 4))
c = R.parse_counts("okay then\nPASSED nothing\nokra\n")
check("counts: words that only start like a marker are not counted",
      (c["tests_run"], c["count_source"]), (None, "none"))
c = R.parse_counts("")
check("counts: empty output", (c["tests_run"], c["tests_failed"], c["count_source"], c["summary_line"]),
      (None, None, "none", None))
c = R.parse_counts("9/9 cases passed\n" + "noise\n" * 5)
check("counts: a summary older than the last five lines is not trusted", c["count_source"], "none")
c = R.parse_counts("9/9 cases passed\n" + "noise\n" * 4)
check("counts: a summary on the fifth line from the end is read", c["tests_run"], 9)
c = R.parse_counts("PASS a\n\n\n   \n3/3 cases passed\n\n")
check("counts: blank lines do not push the summary out", c["tests_run"], 3)
c = R.parse_counts("1/1 cases passed\n2/2 cases passed\n")
check("counts: the last summary line is the one used", c["tests_run"], 2)

G = lambda run, bad: {"tests_run": run, "tests_failed": bad}
check("grade: exit 0 with tests and no failure", R.grade(0, G(5, 0)), "PASS")
check("grade: exit 1", R.grade(1, G(5, 0)), "FAIL")
check("grade: exit 0 but a failed test reported", R.grade(0, G(5, 1)), "FAIL")
check("grade: exit 0 and no count", R.grade(0, G(None, None)), "UNKNOWN")
check("grade: exit 0 and zero tests", R.grade(0, G(0, 0)), "UNKNOWN")
check("grade: exit 2 and no count", R.grade(2, G(None, None)), "FAIL")

# ------------------------------------------------------------------ 2. discovery
TMP = tempfile.mkdtemp(prefix="pf_triage_selftest_")
try:
    fx = os.path.join(TMP, "repo")
    OK = "print('ok one')\nprint('ok two')\nprint('selftest: 2 checks, 0 failed')\n"
    write(fx + "/a_file/selftest.py", OK)
    write(fx + "/a_file/tool_a.py", "import argparse\nsub.add_parser('selftest')\n")
    write(fx + "/b_sub/tool_b.py", "import sys\n# sub.add_parser(\"selftest\")\n"
          "assert sys.argv[1] == 'selftest'\nprint('3/3 cases passed')\n")
    write(fx + "/c_dash/tool_c.py", "import sys\n# sub.add_parser('self-test')\n"
          "assert sys.argv[1] == 'self-test'\nprint('[PASS] x')\nprint('SELF-TEST PASS')\n")
    write(fx + "/d_flag/tool_d.py", "import sys\n# ap.add_argument(\"--self-test\", action='store_true')\n"
          "assert sys.argv[1] == '--self-test'\nprint('SELF-TEST PASS (4 checks)')\n")
    write(fx + "/e_choice/tool_e.py", "import sys\n# ap.add_argument('command', choices=['collect', 'selftest'])\n"
          "assert sys.argv[1] == 'selftest'\nprint('selftest: 5 cases, 0 failed -> PASS')\n")
    write(fx + "/f_none/tool_f.py", "print('I have no test')\n")
    write(fx + "/g_docs/README.md", "notes only\n")
    write(fx + "/h_helper/make_fixtures.py", "# sub.add_parser('selftest')\n")
    write(fx + "/h_helper/mutants.py", "# ap.add_argument('--self-test')\n")
    write(fx + "/i_two/aaa.py", "print('not me')\n")
    write(fx + "/i_two/bbb.py", "# add_parser('selftest')\nprint('1/1 cases passed')\n")
    write(fx + "/i_two/ccc.py", "# add_argument('--self-test')\n")
    write(fx + "/.hidden/selftest.py", OK)
    write(fx + "/top_level_file.py", "# add_parser('selftest')\n")

    plans = {p["tool"]: p for p in R.discover(fx, {})}
    check("discover: folder list (hidden folders and loose files left out)", sorted(plans),
          ["a_file", "b_sub", "c_dash", "d_flag", "e_choice", "f_none", "g_docs", "h_helper", "i_two"])
    check("discover: selftest.py", (plans["a_file"]["discovery"], plans["a_file"]["command"]),
          ("selftest_file", ["{python}", "selftest.py"]))
    check("discover: selftest.py wins over a subcommand in the tool", plans["a_file"]["selftest_entry"], "selftest.py")
    check("discover: selftest subcommand", (plans["b_sub"]["discovery"], plans["b_sub"]["command"]),
          ("subcommand", ["{python}", "tool_b.py", "selftest"]))
    check("discover: self-test subcommand keeps its spelling", plans["c_dash"]["command"],
          ["{python}", "tool_c.py", "self-test"])
    check("discover: --self-test flag", (plans["d_flag"]["discovery"], plans["d_flag"]["command"]),
          ("flag", ["{python}", "tool_d.py", "--self-test"]))
    check("discover: selftest in a choices list", (plans["e_choice"]["discovery"], plans["e_choice"]["command"]),
          ("choice", ["{python}", "tool_e.py", "selftest"]))
    check("discover: script without a self-test", (plans["f_none"]["discovery"], plans["f_none"]["command"]),
          ("none", None))
    check("discover: reason names the script that was searched", "tool_f.py" in plans["f_none"]["reason"], True)
    check("discover: folder without scripts", (plans["g_docs"]["command"], "no Python script" in plans["g_docs"]["reason"]),
          (None, True))
    check("discover: helper scripts are not searched", (plans["h_helper"]["command"], plans["h_helper"]["tool_scripts"]),
          (None, []))
    check("discover: first matching script in name order is used", plans["i_two"]["command"],
          ["{python}", "bbb.py", "selftest"])
    check("discover: other matching scripts are listed", plans["i_two"]["candidates"], ["bbb.py", "ccc.py"])
    check("discover: tool scripts listed", plans["a_file"]["tool_scripts"], ["tool_a.py"])

    ov = {"a_file": {"why": "w", "cmd": ["{python}", "tool_a.py", "x", "{tmp}/y"], "setup": [["{python}", "s.py"]]},
          "f_none": {"not_run": "needs the moon"}, "_ignore": ["g_docs"]}
    plans = {p["tool"]: p for p in R.discover(fx, ov)}
    check("override: command replaces selftest.py", (plans["a_file"]["discovery"], plans["a_file"]["command"]),
          ("override", ["{python}", "tool_a.py", "x", "{tmp}/y"]))
    check("override: setup kept", plans["a_file"]["setup"], [["{python}", "s.py"]])
    check("override: not_run keeps its reason", (plans["f_none"].get("not_run"), plans["f_none"]["reason"]),
          ("needs the moon", "needs the moon"))
    check("override: _ignore removes a folder", "g_docs" in plans, False)
    check("override: unknown folder is an input error",
          "nope" in (raises(R.discover, fx, {"nope": {"not_run": "x"}}) or ""), True)
    check("override: entry without cmd or not_run is an input error",
          "a_file" in (raises(R.discover, fx, {"a_file": {"why": "x"}}) or ""), True)
    check("override: cmd must be a list", "a_file" in (raises(R.discover, fx, {"a_file": {"cmd": "python3 x"}}) or ""), True)
    check("override: entry must be an object", "a_file" in (raises(R.discover, fx, {"a_file": "x"}) or ""), True)
    check("discover: missing repo folder is an input error",
          "not found" in (raises(R.discover, fx + "/missing", {}) or ""), True)

    # -------------------------------------------------------------- 3. real runs
    rp = os.path.join(TMP, "run")
    write(rp + "/t_pass/selftest.py", OK)
    write(rp + "/t_pass/tool.py", "x = 1\n")
    write(rp + "/t_fail_rc/selftest.py", "import sys\nprint('ok a')\nprint('FAIL b')\nprint('selftest: 2 checks, 1 failed')\nsys.exit(1)\n")
    write(rp + "/t_fail_count/selftest.py", "print('selftest: 4 checks, 2 failed')\n")
    write(rp + "/t_crash/selftest.py", "print('ok a')\nraise SystemExit(7)\n")
    write(rp + "/t_silent/selftest.py", "print('all good, trust me')\n")
    write(rp + "/t_slow/selftest.py", "import time\nprint('ok a', flush=True)\ntime.sleep(60)\nprint('1/1 cases passed')\n")
    write(rp + "/t_writes/selftest.py", "open('left_behind.txt', 'w').write('x')\nprint('1/1 cases passed')\n")
    write(rp + "/t_env/selftest.py", "import os\nprint('proxy=' + os.environ.get('https_proxy', '-') + ' no_proxy=' + "
          "os.environ.get('no_proxy', '-') + ' bytecode=' + os.environ.get('PYTHONDONTWRITEBYTECODE', '-'))\n"
          "print('cwd=' + os.path.basename(os.getcwd()))\nprint('1/1 cases passed')\n")
    write(rp + "/t_paths/selftest.py", "import os, sys\nprint('here ' + os.getcwd())\nprint('real ' + os.path.realpath(os.getcwd()))\n"
          "print('file ' + os.path.abspath(sys.argv[0]))\nprint('1/1 cases passed')\n")
    write(rp + "/t_setup/make_fx.py", "import sys, os\nos.makedirs(sys.argv[1])\nopen(sys.argv[1] + '/n.txt', 'w').write('6')\n")
    write(rp + "/t_setup/tool.py", "import sys\nn = int(open(sys.argv[2] + '/n.txt').read())\n"
          "print('tmp=' + sys.argv[2])\nprint('%d/%d cases passed' % (n, n))\n")
    write(rp + "/t_setup_bad/tool.py", "print('9/9 cases passed')\n")
    write(rp + "/t_nostart/tool.py", "print('9/9 cases passed')\n")
    write(rp + "/t_notrun/tool.py", "print('9/9 cases passed')\n")
    write(rp + "/t_none/tool.py", "print('nothing')\n")
    ovp = os.path.join(TMP, "ov.json")
    json.dump({
        "t_setup": {"setup": [["{python}", "make_fx.py", "{tmp}/fx"]], "cmd": ["{python}", "tool.py", "selftest", "{tmp}/fx"]},
        "t_setup_bad": {"setup": [["{python}", "-c", "import sys; print('setup broke'); sys.exit(5)"]],
                        "cmd": ["{python}", "tool.py"]},
        "t_nostart": {"cmd": ["/nonexistent/interpreter", "tool.py"]},
        "t_notrun": {"not_run": "needs the network"},
    }, open(ovp, "w"))
    out = os.path.join(TMP, "results.json")
    log = os.path.join(TMP, "log.txt")
    PRIVATE_TMP = os.path.join(TMP, "runner_tmp")
    os.makedirs(PRIVATE_TMP)
    rc, text = runner("run", "--repo", rp, "--overrides", ovp, "--out", out, "--log", log, "--timeout", "2")
    check("run: exit code 1 when something failed", rc, 1)
    res = json.load(open(out))
    T = {t["tool"]: t for t in res["tools"]}
    check("run: --out is written as a file", os.path.isfile(out), True)
    check("run: status of every tool", {k: v["status"] for k, v in sorted(T.items())}, {
        "t_crash": "FAIL", "t_env": "PASS", "t_fail_count": "FAIL", "t_fail_rc": "FAIL", "t_none": "NO_SELFTEST",
        "t_nostart": "ERROR", "t_notrun": "NOT_RUN", "t_pass": "PASS", "t_paths": "PASS", "t_setup": "PASS",
        "t_setup_bad": "ERROR", "t_silent": "UNKNOWN", "t_slow": "TIMEOUT", "t_writes": "PASS"})
    check("run: tests of a passing tool", (T["t_pass"]["tests_run"], T["t_pass"]["tests_failed"], T["t_pass"]["exit_code"]), (2, 0, 0))
    check("run: command as recorded", T["t_pass"]["command"], "python3 selftest.py")
    check("run: failing exit code recorded with its reason", (T["t_fail_rc"]["exit_code"], T["t_fail_rc"]["tests_failed"], T["t_fail_rc"]["reason"]),
          (1, 1, "exit code 1"))
    check("run: exit 0 with failed tests is FAIL with its reason", (T["t_fail_count"]["exit_code"], T["t_fail_count"]["reason"]),
          (0, "2 failed test(s) reported"))
    check("run: crash exit code kept", (T["t_crash"]["exit_code"], T["t_crash"]["reason"]), (7, "exit code 7"))
    check("run: silent exit 0 is UNKNOWN with a reason", (T["t_silent"]["tests_run"], T["t_silent"]["reason"]),
          (None, "exit code 0 but no test count in the output"))
    check("run: timeout reason and no exit code", (T["t_slow"]["exit_code"], T["t_slow"]["reason"]), (None, "no result after 2 s"))
    check("run: timeout stops near the limit", 1.5 <= (T["t_slow"]["duration_s"] or 0) < 20, True)
    check("run: a file written into the tool folder is reported", T["t_writes"]["files_changed"], ["left_behind.txt"])
    check("run: a clean self-test changes no files", T["t_pass"]["files_changed"], [])
    check("run: setup step ran and {tmp} reached the command", (T["t_setup"]["tests_run"], T["t_setup"]["setup"], T["t_setup"]["command"]),
          (6, ["python3 make_fx.py $TMP/fx"], "python3 tool.py selftest $TMP/fx"))
    logtext = open(log).read()
    check("run: the temp folder's path is replaced by $TMP in the kept output", "tmp=$TMP/fx" in logtext, True)
    check("run: the temp folder is removed afterwards",
          os.listdir(PRIVATE_TMP), [])
    check("run: the repo's path is replaced by <repo> in the kept output",
          ("here <repo>/t_paths" in logtext, "real <repo>/t_paths" in logtext, "file <repo>/t_paths/selftest.py" in logtext,
           rp in logtext, os.path.realpath(rp) in logtext), (True, True, True, False, False))
    moved = os.path.join(TMP, "elsewhere", "deeper")
    shutil.copytree(rp, moved)
    out_moved = os.path.join(TMP, "moved.json")
    runner("run", "--repo", moved, "--overrides", ovp, "--out", out_moved, "--timeout", "2", "--only", "t_paths", "--only", "t_setup", "--only", "t_pass")
    Tm = {t["tool"]: t for t in json.load(open(out_moved))["tools"]}
    check("run: output hashes do not depend on where the repo is",
          [Tm[k]["output_sha256"] for k in ("t_paths", "t_setup", "t_pass")],
          [T[k]["output_sha256"] for k in ("t_paths", "t_setup", "t_pass")])
    check("run: failed setup is ERROR, command not run", (T["t_setup_bad"]["exit_code"], T["t_setup_bad"]["tests_run"], T["t_setup_bad"]["reason"]),
          (5, None, "setup step failed with exit code 5"))
    check("run: missing interpreter is ERROR", (T["t_nostart"]["status"], "could not start" in T["t_nostart"]["reason"]), ("ERROR", True))
    check("run: NOT_RUN carries its reason and no command", (T["t_notrun"]["reason"], T["t_notrun"]["command"], T["t_notrun"]["duration_s"]),
          ("needs the network", None, None))
    check("run: NO_SELFTEST has no command", (T["t_none"]["command"], T["t_none"]["tests_run"]), (None, None))
    check("run: proxy guard and settings reach the self-test",
          "proxy=http://127.0.0.1:9 no_proxy=127.0.0.1,localhost bytecode=1" in logtext, True)
    check("run: the self-test runs inside its own folder", "cwd=t_env" in logtext, True)
    check("run: net_guard recorded", res["net_guard"], R.NET_GUARD)
    sha = hashlib.sha256(open(rp + "/t_pass/selftest.py", "rb").read()).hexdigest()
    check("run: sha256 of the self-test file", (T["t_pass"]["selftest_entry"], T["t_pass"]["selftest_entry_sha256"]), ("selftest.py", sha))
    sha = hashlib.sha256(open(rp + "/t_pass/tool.py", "rb").read()).hexdigest()
    check("run: sha256 of the tool script", T["t_pass"]["tool_scripts"], [{"file": "tool.py", "sha256": sha}])
    check("run: sha256 recorded for a tool without a self-test", len(T["t_none"]["tool_scripts"][0]["sha256"]), 64)
    check("run: output hash and line count", (T["t_pass"]["output_lines"], T["t_pass"]["output_sha256"]),
          (3, hashlib.sha256(b"ok one\nok two\nselftest: 2 checks, 0 failed\n").hexdigest()))
    s = res["summary"]
    check("run: summary counts", [s[k] for k in ("tools", "pass", "fail", "unknown", "timeout", "error", "not_run", "no_selftest", "with_selftest_run")],
          [14, 5, 3, 1, 1, 2, 1, 1, 12])
    check("run: summary test totals", (s["tests_run_total"], s["tests_failed_total"]), (2 + 2 + 4 + 1 + 1 + 6 + 1 + 1, 3))
    check("run: summary overall", (s["overall"], s["exit_code"], s["tools_that_changed_files"]), ("FAIL", 1, 1))
    check("run: tools are in name order", [t["tool"] for t in res["tools"]], sorted(T))
    check("run: last line of the transcript", text.strip().splitlines()[-1].startswith("OVERALL: FAIL  tools=14  pass=5 fail=3 unknown=1 timeout=1 error=2 not_run=1 no_selftest=1"), True)
    if os.path.exists(rp + "/t_writes/left_behind.txt"):
        os.remove(rp + "/t_writes/left_behind.txt")

    rc, text = runner("run", "--repo", rp, "--overrides", ovp, "--out", out, "--only", "t_pass", "--only", "t_setup")
    res2 = json.load(open(out))
    check("run --only: exit 0 when all that ran passed", (rc, res2["summary"]["overall"], [t["tool"] for t in res2["tools"]]),
          (0, "PASS", ["t_pass", "t_setup"]))
    rc, text = runner("run", "--repo", rp, "--overrides", ovp, "--out", out, "--only", "t_pass", "--only", "t_silent")
    check("run: exit 3 when the worst result is UNKNOWN", (rc, json.load(open(out))["summary"]["overall"]), (3, "UNKNOWN"))
    rc, text = runner("run", "--repo", rp, "--overrides", ovp, "--out", out, "--only", "t_none", "--only", "t_notrun")
    check("run: nothing ran at all is UNKNOWN, not PASS", (rc, json.load(open(out))["summary"]["overall"]), (3, "UNKNOWN"))
    rc, text = runner("run", "--repo", rp, "--overrides", ovp, "--out", out, "--only", "t_pass", "--only", "t_nostart")
    check("run: exit 1 when the worst result is ERROR", (rc, json.load(open(out))["summary"]["overall"]), (1, "FAIL"))
    rc, text = runner("run", "--repo", rp, "--overrides", ovp, "--out", out, "--only", "t_pass", "--only", "t_slow", "--timeout", "2")
    check("run: exit 1 when the worst result is TIMEOUT", (rc, json.load(open(out))["summary"]["overall"]), (1, "FAIL"))
    rc, text = runner("run", "--repo", rp, "--overrides", ovp, "--out", out, "--only", "t_missing")
    check("run --only: unknown tool is a usage error", (rc, "t_missing" in text), (2, True))
    rc, text = runner("run", "--repo", rp, "--overrides", os.path.join(TMP, "no_such.json"), "--out", out)
    check("run: unreadable overrides file is exit 2", (rc, "cannot read overrides" in text), (2, True))
    rc, text = runner("run", "--repo", rp, "--overrides", "", "--out", out, "--only", "t_pass")
    check("run: empty --overrides means none", rc, 0)
    rc, text = runner("list", "--repo", rp, "--overrides", ovp)
    check("list: runs nothing and shows each plan", (rc, "t_notrun" in text and "NOT_RUN: needs the network" in text,
                                                     "NO_SELFTEST" in text, "python3 tool.py selftest $TMP/fx" in text), (0, True, True, True))
    rc, text = runner()
    check("no command: usage, exit 2", rc, 2)

    # ------------------------------------------------------------------ 4. compare
    a = os.path.join(TMP, "a.json")
    b = os.path.join(TMP, "b.json")
    json.dump(res, open(a, "w"))
    other = json.loads(json.dumps(res))
    other["generated_utc"] = "2001-01-01T00:00:00Z"
    other["python"] = "0.0"
    other["platform"] = "Elsewhere"
    other["repo_commit"] = "abc"
    other["repo_dirty"] = True
    other["summary"]["duration_s_total"] = 999.0
    for t in other["tools"]:
        t["duration_s"] = 123.0
    json.dump(other, open(b, "w"))
    rc, text = runner("compare", a, b)
    check("compare: only volatile fields differ -> SAME", (rc, text.startswith("SAME")), (0, True))
    for field, value in (("status", "FAIL"), ("tests_run", 99), ("selftest_entry_sha256", "0" * 64),
                         ("command", "python3 other.py"), ("output_sha256", "f" * 64)):
        o2 = json.loads(json.dumps(other))
        o2["tools"][-1][field] = value
        json.dump(o2, open(b, "w"))
        rc, text = runner("compare", a, b)
        check("compare: a different %s is reported with tool and field" % field,
              (rc, "results.tools[t_writes].%s" % field in text), (1, True))
    o2 = json.loads(json.dumps(other))
    o2["summary"]["pass"] += 1
    json.dump(o2, open(b, "w"))
    rc, text = runner("compare", a, b)
    check("compare: a different summary count is reported", (rc, "results.summary.pass" in text), (1, True))
    o2 = json.loads(json.dumps(other))
    del o2["tools"][0]
    json.dump(o2, open(b, "w"))
    rc, text = runner("compare", a, b)
    check("compare: a missing tool is reported", (rc, "14 items against 13" in text), (1, True))
    rc, text = runner("compare", a, os.path.join(TMP, "none.json"))
    check("compare: missing file is exit 2", rc, 2)

    # -------------------------------------------------------------------- 5. guide
    def sym_ok():
        return {"intro": "Intro.", "rules": ["Rule one."],
                "symptoms": [{"id": "S01", "symptom": "It | broke", "you_see": "smoke", "first_tool": "t_pass",
                              "first_command": "python3 t_pass/tool.py", "needs": "nothing",
                              "result_means": {"PASS": "fine", "FAIL": "not fine"},
                              "next_safe_action": "look", "do_not": "panic",
                              "then": [{"tool": "t_fail_rc", "why": "second look"}, {"tool": "t_none", "why": "third"}]}],
                "not_for_triage": {k: "reason for " + k for k in T if k not in ("t_pass", "t_fail_rc", "t_none")},
                "uncovered_symptoms": [{"symptom": "fire", "why_no_tool": "no sensor", "first_look_by_hand": "`look`"}]}

    g = R.build_guide(sym_ok(), res)
    cov = g.split("## Coverage")[1].split("## Gaps")[0]
    rows = {l.split("|")[1].strip().strip("`"): [c.strip() for c in l.split("|")[1:-1]]
            for l in cov.splitlines() if l.startswith("| `t_")}
    check("guide: one coverage row per tool", sorted(k for k in rows if len(rows[k]) == 9), sorted(T))
    check("guide: row numbers come from the results", rows["t_pass"][1:7],
          ["S01", "PASS", "2", "0", "%.2f" % (T["t_pass"]["duration_s"] or 0), "selftest_file"])
    check("guide: a failing row shows its run and failed counts", rows["t_fail_rc"][2:5], ["FAIL", "2", "1"])
    check("guide: row hash is the first 12 of the recorded sha256", rows["t_pass"][8], "`%s`" % (T["t_pass"]["selftest_entry_sha256"] or "")[:12])
    check("guide: tool without a self-test shows dashes and its script hash", (rows["t_none"][2:6], rows["t_none"][8]),
          (["NO_SELFTEST", "-", "-", "-"], "`%s`" % T["t_none"]["tool_scripts"][0]["sha256"][:12]))
    check("guide: unmapped tool shows its reason", rows["t_env"][1], "none: reason for t_env")
    check("guide: totals line uses the summary fields",
          "`tools` = 14, `with_selftest_run` = 12, `pass` = 5, `fail` = 3, `unknown` = 1, `timeout` = 1, `error` = 2, "
          "`not_run` = 1, `no_selftest` = 1, `tests_run_total` = 18, `tests_failed_total` = 3" in g, True)
    check("guide: gaps list NOT_RUN and NO_SELFTEST with reasons",
          ("| `t_notrun` | NOT_RUN | needs the network |" in g, "| `t_none` | NO_SELFTEST |" in g), (True, True))
    check("guide: failed self-tests are listed", ("| `t_slow` | TIMEOUT | no result after 2 s |" in g,
                                                  "| `t_silent` | UNKNOWN |" in g, "| `t_nostart` | ERROR |" in g,
                                                  "| `t_fail_rc` | FAIL | exit code 1 |" in g), (True, True, True, True))
    check("guide: a passing tool is not listed as failed or as a gap", g.split("## Gaps")[1].count("`t_pass`"), 0)
    check("guide: pipe characters in text are escaped", "It \\| broke" in g, True)
    check("guide: symptom section shows first tool status and count", "(self-test in this repo: PASS, 2 tests)" in g, True)
    check("guide: uncovered symptoms are listed", "| fire | no sensor | `look` |" in g, True)
    check("guide: run facts shown", "`generated_utc` = %s" % res["generated_utc"] in g, True)
    allpass = json.loads(json.dumps(res2))
    sy = sym_ok()
    sy["symptoms"][0]["then"] = [{"tool": "t_setup", "why": "x"}]
    sy["not_for_triage"] = {}
    g2 = R.build_guide(sy, allpass)
    check("guide: with nothing failed both lists say None", g2.count("\nNone.\n"), 2)

    def problem(change):
        sy = sym_ok()
        change(sy)
        return raises(R.build_guide, sy, res) or ""

    check("guide: a repo tool that is not mapped stops the build",
          "repo tool not mapped: t_env" in problem(lambda s: s["not_for_triage"].pop("t_env")), True)
    check("guide: a symptom naming an unknown first tool stops the build",
          "S01: names a tool that is not in the repo: ghost" in problem(lambda s: s["symptoms"][0].update(first_tool="ghost")), True)
    check("guide: an unknown tool under then stops the build",
          "not in the repo: ghost" in problem(lambda s: s["symptoms"][0]["then"].append({"tool": "ghost", "why": "x"})), True)
    check("guide: a tool both used and excused stops the build",
          "t_pass is used by a symptom and also listed" in problem(lambda s: s["not_for_triage"].update(t_pass="x")), True)
    check("guide: an excused tool that does not exist stops the build",
          "not_for_triage names a tool that is not in the repo: ghost" in problem(lambda s: s["not_for_triage"].update(ghost="x")), True)
    for field in ("you_see", "first_command", "needs", "result_means", "next_safe_action", "then", "do_not"):
        sy = sym_ok()
        sy["symptoms"][0].pop(field)
        check("guide: a symptom without %s is a listed problem" % field,
              "S01: missing field %s" % field in R.check_symptoms(sy, res)[0], True)
    check("guide: a repeated id stops the build",
          "symptom id used twice: S01" in problem(lambda s: s["symptoms"].append(dict(s["symptoms"][0]))), True)
    check("guide: first tool repeated under then stops the build",
          "first tool is also listed under then" in problem(lambda s: s["symptoms"][0]["then"].append({"tool": "t_pass", "why": "x"})), True)
    check("guide: an uncovered symptom without a first look stops the build",
          "missing field first_look_by_hand" in problem(lambda s: s["uncovered_symptoms"][0].pop("first_look_by_hand")), True)
    symp = os.path.join(TMP, "sym.json")
    json.dump(sym_ok(), open(symp, "w"))
    json.dump(res, open(a, "w"))
    gout = os.path.join(TMP, "G.md")
    rc, text = runner("guide", "--results", a, "--symptoms", symp, "--out", gout)
    check("guide command: writes the same text as build_guide", (rc, open(gout).read() == g), (0, True))
    bad = sym_ok()
    bad["not_for_triage"].pop("t_env")
    json.dump(bad, open(symp, "w"))
    os.remove(gout)
    rc, text = runner("guide", "--results", a, "--symptoms", symp, "--out", gout)
    check("guide command: a bad mapping is exit 2 and writes nothing", (rc, os.path.exists(gout), "t_env" in text), (2, False, True))

    # ------------------------------------------------- 6. this repo's own guide data
    real_sym = json.load(open(os.path.join(HERE, "symptoms.json")))
    real_ov = json.load(open(os.path.join(HERE, "overrides.json")))
    real_plans = R.discover(REPO, real_ov)
    fake = {"tools": [{"tool": p["tool"]} for p in real_plans]}
    problems, used = R.check_symptoms(real_sym, fake)
    check("real repo: symptoms.json maps every tool folder and names no unknown tool", problems, [])
    check("real repo: at least 25 tool folders found", len(real_plans) >= 25, True)
    missing = []
    for srec in real_sym["symptoms"]:
        words = srec["first_command"].replace("&&", " ").replace(";", " ").replace("|", " ").split()
        for i, wd in enumerate(words):
            if wd == "python3" and i + 1 < len(words):
                if not os.path.isfile(os.path.join(REPO, words[i + 1])):
                    missing.append("%s: %s" % (srec["id"], words[i + 1]))
                if not words[i + 1].startswith(srec["first_tool"] + "/"):
                    missing.append("%s: %s is not in %s/" % (srec["id"], words[i + 1], srec["first_tool"]))
        if "python3" not in words:
            missing.append("%s: no python3 command" % srec["id"])
    check("real repo: every first command starts a script that exists in the first tool's folder", missing, [])
    check("real repo: symptom ids are S01.. in order", [x["id"] for x in real_sym["symptoms"]],
          ["S%02d" % (i + 1) for i in range(len(real_sym["symptoms"]))])
    check("real repo: every symptom explains at least three results",
          [x["id"] for x in real_sym["symptoms"] if len(x["result_means"]) < 3], [])
    check("real repo: this folder is found with its own selftest.py",
          [(p["discovery"], p["command"]) for p in real_plans if p["tool"] == os.path.basename(HERE)],
          [("selftest_file", ["{python}", "selftest.py"])])
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print("selftest: %d checks, %d passed, %d failed" % (passed + failed, passed, failed))
sys.exit(1 if failed else 0)
