#!/usr/bin/env python3
"""mutants.py - break run_selftests.py in one place at a time and check that
selftest.py notices each time through a failed check, not through a crash.

Usage: python3 mutants.py      (exit 0 when every mutant is caught by a failed check)
Offline. Works on copies in a temp folder; the files here are not changed."""
import concurrent.futures
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

MUTANTS = [
    ("M01 a non-zero exit code is not a failure", 'if exit_code != 0:', 'if exit_code < 0:'),
    ("M02 reported failed tests are ignored", 'if counts["tests_failed"]:', 'if False:'),
    ("M03 exit 0 without a test count passes", 'if not counts["tests_run"]:\n        return "UNKNOWN"',
     'if not counts["tests_run"]:\n        return "PASS"'),
    ("M04 summary searched in the last 50 lines", 'lines[-5:]', 'lines[-50:]'),
    ("M05 any a/b fraction is a summary", 'if m and RX_WORD.search(line):', 'if m:'),
    ("M06 'x of y passed' read the wrong way round",
     'm = RX_OF.search(line)\n    if m:\n        return int(m.group(2)),',
     'm = RX_OF.search(line)\n    if m:\n        return int(m.group(1)),'),
    ("M07 'passed, failed' total leaves out the failed ones",
     'return int(m.group(1)) + int(m.group(2)), int(m.group(2))', 'return int(m.group(1)), int(m.group(2))'),
    ("M08 fail marker lines are not counted", 'failed = sum(1 for l in lines if RX_LINE_FAIL.match(l))', 'failed = 0'),
    ("M09 pass markers match the start of any word", r'(\[PASS\]|PASS\b|ok\b|CASE PASS\b)', r'(\[PASS\]|PASS|ok|CASE PASS)'),
    ("M10 helper scripts are searched for a self-test", ' and not HELPER.match(n)', ''),
    ("M11 hidden folders are treated as tools", ' and not n.startswith(".")', ''),
    ("M12 selftest.py is not looked for", 'if os.path.isfile(os.path.join(folder, "selftest.py")):', 'if False:'),
    ("M13 overrides for unknown folders are accepted", 'if unknown:', 'if False:'),
    ("M14 --self-test flags are not found", 'found.append((script, "flag", m.group(1)))', 'pass'),
    ("M15 selftest in a choices list is not found", 'm = RX_CHOICE.search(text)', 'm = None'),
    ("M16 a timeout is reported as FAIL", 'rec["status"] = "TIMEOUT"', 'rec["status"] = "FAIL"'),
    ("M17 a failed setup step is ignored", 'if p.returncode != 0:\n                    output += text', 'if False:\n                    output += text'),
    ("M18 files written by a self-test are not reported",
     'rec["files_changed"] = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))',
     'rec["files_changed"] = []'),
    ("M19 the temp folder is left behind", 'shutil.rmtree(tmp, ignore_errors=True)', 'pass'),
    ("M20 the proxy guard is not set", 'env[k] = "http://127.0.0.1:9"', 'env.pop(k, None)'),
    ("M21 UNKNOWN does not change the overall result", 'elif s["unknown"]:', 'elif False:'),
    ("M22 a run where nothing ran is PASS", 'elif s["with_selftest_run"] == 0:', 'elif False:'),
    ("M23 TIMEOUT and ERROR do not fail the run", 'if s["fail"] or s["timeout"] or s["error"]:', 'if s["fail"]:'),
    ("M24 compare ignores the status", 'VOLATILE_TOOL = ("duration_s",)', 'VOLATILE_TOOL = ("duration_s", "status")'),
    ("M25 compare ignores a missing tool", 'if len(a) != len(b):', 'if False:'),
    ("M26 the guide accepts a tool that is not mapped", 'if tool not in used and tool not in not_for:', 'if False:'),
    ("M27 the guide accepts an unknown follow-up tool",
     'if tool not in repo_tools:\n                problems.append("%s: names a tool',
     'if tool not in repo_tools and tool == s.get("first_tool"):\n                problems.append("%s: names a tool'),
    ("M28 the guide shows 0 failed for every tool", '"-" if t["tests_failed"] is None else t["tests_failed"],',
     '"-" if t["tests_failed"] is None else 0,'),
    ("M29 the total counts tools, not tests", 's["tests_run_total"] = sum(t["tests_run"] or 0 for t in tools)',
     's["tests_run_total"] = sum(1 for t in tools)'),
    ("M30 the hash is of the file name, not the file",
     'rec["selftest_entry_sha256"] = sha256_file(os.path.join(folder, entry))',
     'rec["selftest_entry_sha256"] = hashlib.sha256(entry.encode()).hexdigest()'),
    ("M31 --only accepts unknown tool names", 'if missing:\n            raise InputError("--only', 'if False:\n            raise InputError("--only'),
    ("M32 NOT_RUN is reported as NO_SELFTEST", 'rec["status"] = "NOT_RUN"', 'rec["status"] = "NO_SELFTEST"'),
    ("M33 a tool both used and excused is accepted", 'if tool in used and tool in not_for:', 'if False:'),
    ("M34 the guide accepts a symptom with missing fields", 'if key not in s:', 'if False:'),
    ("M35 the guide command writes the file before checking", 'text = build_guide(sym, results)\n    with open(a.out, "w") as f:\n        f.write(text)',
     'open(a.out, "w").close()\n    text = build_guide(sym, results)\n    with open(a.out, "w") as f:\n        f.write(text)'),
    ("M37 absolute paths are left in the kept output", 'output = normalize_output(output, repo, tmp)', 'pass'),
    ("M38 only the temp path is replaced, not the repo path", 'for real, name in ((tmp, "$TMP"), (repo, "<repo>")):', 'for real, name in ((tmp, "$TMP"),):'),
    ("M36 the self-test does not run in its own folder", 'p = subprocess.run(cmd, cwd=folder, env=env,', 'p = subprocess.run(cmd, cwd=repo, env=env,'),
]


def run_mutant(item):
    name, old, new = item
    src = open(os.path.join(HERE, "run_selftests.py")).read()
    if src.count(old) != 1:
        return name, "BAD MUTANT (text found %d times)" % src.count(old)
    tmp = tempfile.mkdtemp(prefix="pf_triage_mutant_")
    try:
        work = os.path.join(tmp, "triage")
        os.makedirs(work)
        for f in ("selftest.py", "symptoms.json", "overrides.json"):
            shutil.copy(os.path.join(HERE, f), work)
        with open(os.path.join(work, "run_selftests.py"), "w") as f:
            f.write(src.replace(old, new))
        env = dict(os.environ, PF_TRIAGE_REPO=REPO, PYTHONDONTWRITEBYTECODE="1")
        try:
            p = subprocess.run([sys.executable, os.path.join(work, "selftest.py")], stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, env=env, timeout=300)
        except subprocess.TimeoutExpired:
            return name, "KILLED (self-test hung)"
        out = p.stdout.decode("utf-8", "replace")
        fails = [l for l in out.splitlines() if l.startswith("FAIL ")]
        if p.returncode == 0:
            return name, "SURVIVED"
        if "Traceback" in out or not fails:
            return name, "KILLED by a crash"
        return name, "KILLED by %d failed check(s), first: %s" % (len(fails), fails[0][5:90])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        results = list(ex.map(run_mutant, MUTANTS))
    by_check = crash = survived = bad = 0
    for name, verdict in results:
        print("%-58s %s" % (name, verdict))
        if verdict.startswith("KILLED by a crash") or "hung" in verdict:
            crash += 1
        elif verdict.startswith("KILLED"):
            by_check += 1
        elif verdict == "SURVIVED":
            survived += 1
        else:
            bad += 1
    print("mutants: %d, killed by a failed check: %d, killed by a crash: %d, survived: %d, bad: %d" % (
        len(results), by_check, crash, survived, bad))
    return 0 if by_check == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
