#!/usr/bin/env python3
"""run_selftests.py - find and run every tool's offline self-test in this repo,
write one results file, and generate the triage guide from it.

Python 3.8+ standard library only. It never talks to a validator: it only starts
the self-tests that the tools ship with, each in its own folder.

Commands
  run      discover and run the self-tests, write the results JSON
  list     show what would be run, run nothing
  guide    write TRIAGE.md from the results JSON and symptoms.json
  compare  compare two results files, ignoring fields that change on every run

How a self-test is found (first match wins, per tool folder)
  1. an entry in overrides.json (a command with arguments, or a reason not to run)
  2. a file named selftest.py                      -> python3 selftest.py
  3. a script with a selftest / self-test command  -> python3 <script> selftest
  4. a script with a --self-test flag              -> python3 <script> --self-test
  5. nothing found                                  -> NO_SELFTEST (a listed gap)

Status per tool
  PASS         exit code 0, a test count could be read, no failed test
  FAIL         exit code not 0, or a failed test was reported
  UNKNOWN      exit code 0 but no test count could be read from the output
  TIMEOUT      the self-test ran longer than --timeout seconds
  ERROR        the self-test (or its setup step) could not be started
  NOT_RUN      overrides.json says not to run it here, with the reason
  NO_SELFTEST  the folder has no self-test

Exit code of `run`: 0 every self-test that ran is PASS, 1 a FAIL / TIMEOUT / ERROR,
3 an UNKNOWN and nothing worse, 2 usage or input error. NOT_RUN and NO_SELFTEST do
not change the exit code; they are counted in `summary` and listed in the guide.

Output: each self-test's output is kept with the repo's and the temp folder's absolute
paths replaced by <repo> and $TMP, so `output_sha256` is the same wherever the repo
is cloned.

Network: the self-tests are meant to be offline. As a soft guard the runner points
the proxy variables at a closed local port, so a stray urllib call fails at once.
That is not a sandbox; it is recorded in the results as `net_guard`.
"""
import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time

VERSION = "1.0.0"

HELPER = re.compile(r"^(selftest|mutants|crosscheck|make_.*|test_.*)\.py$")
RX_SUB = re.compile(r"""add_parser\(\s*["'](selftest|self-test)["']""")
RX_CHOICE = re.compile(r"""choices\s*=\s*\[[^\]]*["'](selftest|self-test)["']""")
RX_FLAG = re.compile(r"""add_argument\(\s*["'](--self-test|--selftest)["']""")

# Fields that differ between two honest runs of the same tree.
VOLATILE_TOP = ("generated_utc", "python", "platform", "repo_commit", "repo_dirty")
VOLATILE_SUMMARY = ("duration_s_total",)
VOLATILE_TOOL = ("duration_s",)

NET_GUARD = "proxy variables set to http://127.0.0.1:9 (closed port); not a sandbox"

RUN_STATES = ("PASS", "FAIL", "UNKNOWN", "TIMEOUT", "ERROR")
ALL_STATES = RUN_STATES + ("NOT_RUN", "NO_SELFTEST")


class InputError(Exception):
    pass


# ---------------------------------------------------------------- small helpers
def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def tree_hashes(folder):
    """{relative path: sha256} for every file under folder, without __pycache__."""
    out = {}
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(files):
            full = os.path.join(root, name)
            if os.path.islink(full) or not os.path.isfile(full):
                continue
            out[os.path.relpath(full, folder)] = sha256_file(full)
    return out


def load_json(path, what):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise InputError("cannot read %s %s: %s" % (what, path, e))


def child_env():
    env = dict(os.environ)
    for k in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
        env[k] = "http://127.0.0.1:9"
    env["no_proxy"] = env["NO_PROXY"] = "127.0.0.1,localhost"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def show_cmd(cmd):
    """Command as shown in the results: the interpreter and temp folder are named, not spelled out."""
    return " ".join(cmd)


def fill(parts, python, tmp):
    return [p.replace("{python}", python).replace("{tmp}", tmp) for p in parts]


# ------------------------------------------------------------------- discovery
def tool_scripts(folder):
    """Top-level Python files that are the tool itself (helpers left out)."""
    return sorted(n for n in os.listdir(folder)
                  if n.endswith(".py") and not HELPER.match(n)
                  and os.path.isfile(os.path.join(folder, n)))


def discover_one(folder, name, overrides):
    """Return a plan dict for one tool folder."""
    plan = {"tool": name, "discovery": "none", "command": None, "setup": [],
            "selftest_entry": None, "reason": None, "candidates": []}
    scripts = tool_scripts(folder)
    plan["tool_scripts"] = scripts
    ov = overrides.get(name)
    if ov is not None:
        if not isinstance(ov, dict):
            raise InputError("overrides entry for %s must be an object" % name)
        plan["discovery"] = "override"
        plan["reason"] = ov.get("why")
        if "not_run" in ov:
            plan["not_run"] = str(ov["not_run"])
            plan["reason"] = str(ov["not_run"])
            return plan
        cmd = ov.get("cmd")
        if not (isinstance(cmd, list) and len(cmd) >= 2 and all(isinstance(x, str) for x in cmd)):
            raise InputError("overrides entry for %s needs \"cmd\" (a list) or \"not_run\"" % name)
        plan["command"] = cmd
        plan["setup"] = ov.get("setup", [])
        plan["selftest_entry"] = cmd[1]
        return plan
    if os.path.isfile(os.path.join(folder, "selftest.py")):
        plan.update(discovery="selftest_file", command=["{python}", "selftest.py"],
                    selftest_entry="selftest.py")
        return plan
    found = []
    for script in scripts:
        try:
            with open(os.path.join(folder, script), errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        m = RX_SUB.search(text)
        if m:
            found.append((script, "subcommand", m.group(1)))
            continue
        m = RX_CHOICE.search(text)
        if m:
            found.append((script, "choice", m.group(1)))
            continue
        m = RX_FLAG.search(text)
        if m:
            found.append((script, "flag", m.group(1)))
    if found:
        script, kind, word = found[0]
        plan.update(discovery=kind, command=["{python}", script, word], selftest_entry=script)
        plan["candidates"] = [f[0] for f in found]
        return plan
    plan["reason"] = "no selftest.py and no selftest command or flag in " + (
        ", ".join(scripts) if scripts else "any script (no Python script in the folder)")
    return plan


def discover(repo, overrides):
    if not os.path.isdir(repo):
        raise InputError("repo folder not found: %s" % repo)
    ignore = set(overrides.get("_ignore", []))
    names = sorted(n for n in os.listdir(repo)
                   if os.path.isdir(os.path.join(repo, n)) and not n.startswith(".")
                   and n not in ignore)
    unknown = sorted(k for k in overrides if not k.startswith("_") and k not in names)
    if unknown:
        raise InputError("overrides.json names folders that do not exist: %s" % ", ".join(unknown))
    return [discover_one(os.path.join(repo, n), n, overrides) for n in names]


# --------------------------------------------------------------- reading output
RX_OF = re.compile(r"(\d+)\s+of\s+(\d+)\s+passed", re.I)
RX_SLASH = re.compile(r"(?<![\d/.])(\d+)\s*/\s*(\d+)(?![\d/])")
RX_N_FAILED = re.compile(r"(\d+)\s+(?:checks|cases|assertions|tests)\b.*?(\d+)\s+failed", re.I)
RX_PASS_FAIL = re.compile(r"(\d+)\s+passed,\s*(\d+)\s+failed", re.I)
RX_N_PASSED = re.compile(r"(\d+)\s+(?:checks|cases|assertions|tests)\s+passed", re.I)
RX_PAREN = re.compile(r"\((\d+)\s+(?:checks|cases|assertions|tests)\)", re.I)
RX_WORD = re.compile(r"pass|ok|self-?test", re.I)
RX_LINE_PASS = re.compile(r"^\s*(\[PASS\]|PASS\b|ok\b|CASE PASS\b)")
RX_LINE_FAIL = re.compile(r"^\s*(\[FAIL\]|FAIL\b|not ok\b|CASE FAIL\b|FAILED\b)")


def parse_summary_line(line):
    """Return (tests_run, tests_failed) if the line is a summary line, else None."""
    m = RX_OF.search(line)
    if m:
        return int(m.group(2)), int(m.group(2)) - int(m.group(1))
    m = RX_SLASH.search(line)
    if m and RX_WORD.search(line):
        return int(m.group(2)), int(m.group(2)) - int(m.group(1))
    m = RX_N_FAILED.search(line)
    if m:
        return int(m.group(1)), int(m.group(2))
    m = RX_PASS_FAIL.search(line)
    if m:
        return int(m.group(1)) + int(m.group(2)), int(m.group(2))
    m = RX_N_PASSED.search(line) or RX_PAREN.search(line)
    if m:
        return int(m.group(1)), 0
    return None


def parse_counts(text):
    """Read the number of tests from a self-test's output.

    A summary line among the last five non-empty lines is trusted first; if there is
    none, lines that start with a pass or fail marker are counted."""
    lines = [l for l in text.splitlines() if l.strip()]
    for line in reversed(lines[-5:]):
        got = parse_summary_line(line)
        if got is not None:
            run, failed = got
            return {"tests_run": run, "tests_failed": max(failed, 0),
                    "count_source": "summary_line", "summary_line": line.strip()[:200]}
    passed = sum(1 for l in lines if RX_LINE_PASS.match(l))
    failed = sum(1 for l in lines if RX_LINE_FAIL.match(l))
    if passed + failed:
        return {"tests_run": passed + failed, "tests_failed": failed,
                "count_source": "counted_lines",
                "summary_line": (lines[-1].strip()[:200] if lines else None)}
    return {"tests_run": None, "tests_failed": None, "count_source": "none",
            "summary_line": (lines[-1].strip()[:200] if lines else None)}


def normalize_output(text, repo, tmp):
    """Replace the repo's and the temp folder's absolute paths, so that the stored
    output and its hash do not depend on where the repo was cloned."""
    pairs = []
    for real, name in ((tmp, "$TMP"), (repo, "<repo>")):
        for variant in {real, os.path.realpath(real), os.path.abspath(real)}:
            pairs.append((variant, name))
    for variant, name in sorted(pairs, key=lambda x: -len(x[0])):
        text = text.replace(variant, name)
    return text


def grade(exit_code, counts):
    if exit_code != 0:
        return "FAIL"
    if counts["tests_failed"]:
        return "FAIL"
    if not counts["tests_run"]:
        return "UNKNOWN"
    return "PASS"


# --------------------------------------------------------------------- running
def run_one(repo, plan, python, timeout):
    folder = os.path.join(repo, plan["tool"])
    rec = {"tool": plan["tool"], "status": None, "discovery": plan["discovery"],
           "command": None, "setup": [], "exit_code": None,
           "tests_run": None, "tests_failed": None, "count_source": "none",
           "summary_line": None, "duration_s": None,
           "selftest_entry": plan["selftest_entry"], "selftest_entry_sha256": None,
           "tool_scripts": [{"file": s, "sha256": sha256_file(os.path.join(folder, s))}
                            for s in plan["tool_scripts"]],
           "files_changed": [], "output_lines": None, "output_sha256": None,
           "reason": plan["reason"]}
    entry = plan["selftest_entry"]
    if entry and os.path.isfile(os.path.join(folder, entry)):
        rec["selftest_entry_sha256"] = sha256_file(os.path.join(folder, entry))
    if "not_run" in plan:
        rec["status"] = "NOT_RUN"
        return rec, ""
    if plan["command"] is None:
        rec["status"] = "NO_SELFTEST"
        return rec, ""
    rec["command"] = show_cmd(fill(plan["command"], "python3", "$TMP"))
    rec["setup"] = [show_cmd(fill(s, "python3", "$TMP")) for s in plan["setup"]]
    before = tree_hashes(folder)
    tmp = tempfile.mkdtemp(prefix="pf_selftest_")
    env = child_env()
    output = ""
    start = time.monotonic()
    try:
        steps = [fill(s, python, tmp) for s in plan["setup"]] + [fill(plan["command"], python, tmp)]
        for i, cmd in enumerate(steps):
            last = i == len(steps) - 1
            left = timeout - (time.monotonic() - start)
            try:
                p = subprocess.run(cmd, cwd=folder, env=env, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   timeout=max(left, 0.01))
            except subprocess.TimeoutExpired as e:
                output += (e.stdout or b"").decode("utf-8", "replace")
                rec["status"] = "TIMEOUT"
                rec["reason"] = "no result after %g s" % timeout
                break
            except OSError as e:
                rec["status"] = "ERROR"
                rec["reason"] = "could not start %s: %s" % (cmd[0] if last else "setup step", e.strerror)
                break
            text = p.stdout.decode("utf-8", "replace")
            if not last:
                if p.returncode != 0:
                    output += text
                    rec["status"] = "ERROR"
                    rec["exit_code"] = p.returncode
                    rec["reason"] = "setup step failed with exit code %d" % p.returncode
                    break
                continue
            output += text
            rec["exit_code"] = p.returncode
            counts = parse_counts(text)
            rec.update(counts)
            rec["status"] = grade(p.returncode, counts)
            if rec["status"] == "FAIL":
                rec["reason"] = ("exit code %d" % p.returncode if p.returncode != 0
                                 else "%d failed test(s) reported" % counts["tests_failed"])
            elif rec["status"] == "UNKNOWN":
                rec["reason"] = "exit code 0 but no test count in the output"
    finally:
        rec["duration_s"] = round(time.monotonic() - start, 3)
        shutil.rmtree(tmp, ignore_errors=True)
    output = normalize_output(output, repo, tmp)
    after = tree_hashes(folder)
    rec["files_changed"] = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    rec["output_lines"] = len(output.splitlines())
    rec["output_sha256"] = hashlib.sha256(output.encode()).hexdigest()
    return rec, output


def summarize(tools):
    s = {"tools": len(tools)}
    for st in ALL_STATES:
        s[st.lower()] = sum(1 for t in tools if t["status"] == st)
    s["with_selftest_run"] = sum(1 for t in tools if t["status"] in RUN_STATES)
    s["tests_run_total"] = sum(t["tests_run"] or 0 for t in tools)
    s["tests_failed_total"] = sum(t["tests_failed"] or 0 for t in tools)
    s["tools_that_changed_files"] = sum(1 for t in tools if t["files_changed"])
    s["duration_s_total"] = round(sum(t["duration_s"] or 0 for t in tools), 3)
    if s["fail"] or s["timeout"] or s["error"]:
        s["overall"], s["exit_code"] = "FAIL", 1
    elif s["unknown"]:
        s["overall"], s["exit_code"] = "UNKNOWN", 3
    elif s["with_selftest_run"] == 0:
        s["overall"], s["exit_code"] = "UNKNOWN", 3
    else:
        s["overall"], s["exit_code"] = "PASS", 0
    return s


def git_state(repo):
    try:
        head = subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, timeout=20)
        if head.returncode != 0:
            return None, None
        dirty = subprocess.run(["git", "-C", repo, "status", "--porcelain"], stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=20)
        return head.stdout.decode().strip(), bool(dirty.stdout.strip())
    except (OSError, subprocess.TimeoutExpired):
        return None, None


def cmd_run(a):
    overrides = load_json(a.overrides, "overrides") if a.overrides else {}
    plans = discover(a.repo, overrides)
    if a.only:
        missing = sorted(set(a.only) - {p["tool"] for p in plans})
        if missing:
            raise InputError("--only names unknown tool folders: %s" % ", ".join(missing))
        plans = [p for p in plans if p["tool"] in a.only]
    commit, dirty = git_state(a.repo)
    tools = []
    log = []
    for plan in plans:
        rec, output = run_one(a.repo, plan, a.python, a.timeout)
        tools.append(rec)
        n = "-" if rec["tests_run"] is None else str(rec["tests_run"])
        t = "-" if rec["duration_s"] is None else "%.2fs" % rec["duration_s"]
        line = "%-11s %-22s tests=%-4s %-7s %s" % (rec["status"], rec["tool"], n, t,
                                                    rec["command"] or rec["reason"] or "")
        print(line)
        log.append("=" * 78 + "\n" + line + "\n" + output)
    summary = summarize(tools)
    res = {"tool": "run_selftests", "version": VERSION,
           "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "python": platform.python_version(), "platform": platform.system(),
           "repo_commit": commit, "repo_dirty": dirty,
           "timeout_s": a.timeout, "net_guard": NET_GUARD,
           "summary": summary, "tools": tools}
    with open(a.out, "w") as f:
        json.dump(res, f, indent=1, sort_keys=True)
        f.write("\n")
    if a.log:
        with open(a.log, "w") as f:
            f.write("\n".join(log))
    print("OVERALL: %s  tools=%d  pass=%d fail=%d unknown=%d timeout=%d error=%d "
          "not_run=%d no_selftest=%d  tests=%d  (exit %d)" % (
              summary["overall"], summary["tools"], summary["pass"], summary["fail"],
              summary["unknown"], summary["timeout"], summary["error"], summary["not_run"],
              summary["no_selftest"], summary["tests_run_total"], summary["exit_code"]))
    return summary["exit_code"]


def cmd_list(a):
    overrides = load_json(a.overrides, "overrides") if a.overrides else {}
    for plan in discover(a.repo, overrides):
        if "not_run" in plan:
            what = "NOT_RUN: " + plan["not_run"]
        elif plan["command"] is None:
            what = "NO_SELFTEST: " + plan["reason"]
        else:
            what = show_cmd(fill(plan["command"], "python3", "$TMP"))
        print("%-22s %-13s %s" % (plan["tool"], plan["discovery"], what))
    return 0


# --------------------------------------------------------------------- compare
def strip_volatile(res):
    r = json.loads(json.dumps(res))
    dropped = 0
    for k in VOLATILE_TOP:
        if k in r:
            del r[k]
            dropped += 1
    for k in VOLATILE_SUMMARY:
        if k in r.get("summary", {}):
            del r["summary"][k]
            dropped += 1
    for t in r.get("tools", []):
        for k in VOLATILE_TOOL:
            if k in t:
                del t[k]
                dropped += 1
    return r, dropped


def diff_values(a, b, path, out):
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                out.append("%s.%s: only in %s" % (path, k, "first" if k in a else "second"))
            else:
                diff_values(a[k], b[k], path + "." + k, out)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append("%s: %d items against %d" % (path, len(a), len(b)))
            return
        for i, (x, y) in enumerate(zip(a, b)):
            label = x.get("tool", i) if isinstance(x, dict) else i
            diff_values(x, y, "%s[%s]" % (path, label), out)
    elif a != b:
        out.append("%s: %r against %r" % (path, a, b))


def cmd_compare(a):
    one, d1 = strip_volatile(load_json(a.first, "results"))
    two, d2 = strip_volatile(load_json(a.second, "results"))
    diffs = []
    diff_values(one, two, "results", diffs)
    if diffs:
        print("DIFFERENT: %d field(s) differ after leaving out the volatile ones" % len(diffs))
        for d in diffs[:50]:
            print("  " + d)
        return 1
    print("SAME: every field matches (%d volatile fields left out of the first file, %d of the second: "
          "%s)" % (d1, d2, ", ".join(VOLATILE_TOP + VOLATILE_SUMMARY + VOLATILE_TOOL)))
    return 0


# ----------------------------------------------------------------------- guide
def check_symptoms(sym, results):
    """Validate symptoms.json against the results. Return (problems, tool -> [symptom ids])."""
    problems = []
    repo_tools = [t["tool"] for t in results["tools"]]
    used = {}
    ids = set()
    for s in sym.get("symptoms", []):
        sid = s.get("id", "?")
        if sid in ids:
            problems.append("symptom id used twice: %s" % sid)
        ids.add(sid)
        for key in ("id", "symptom", "you_see", "first_tool", "first_command", "needs", "result_means",
                    "next_safe_action", "then", "do_not"):
            if key not in s:
                problems.append("%s: missing field %s" % (sid, key))
        refs = [s.get("first_tool")] + [x.get("tool") for x in s.get("then", [])]
        for tool in refs:
            if tool not in repo_tools:
                problems.append("%s: names a tool that is not in the repo: %s" % (sid, tool))
            else:
                used.setdefault(tool, [])
                if sid not in used[tool]:
                    used[tool].append(sid)
        if refs.count(s.get("first_tool")) > 1:
            problems.append("%s: the first tool is also listed under then" % sid)
    not_for = sym.get("not_for_triage", {})
    for tool in repo_tools:
        if tool in used and tool in not_for:
            problems.append("%s is used by a symptom and also listed in not_for_triage" % tool)
        if tool not in used and tool not in not_for:
            problems.append("repo tool not mapped: %s (add it to a symptom or to not_for_triage)" % tool)
    for tool in not_for:
        if tool not in repo_tools:
            problems.append("not_for_triage names a tool that is not in the repo: %s" % tool)
    for g in sym.get("uncovered_symptoms", []):
        for key in ("symptom", "why_no_tool", "first_look_by_hand"):
            if key not in g:
                problems.append("uncovered symptom is missing field %s" % key)
    return problems, used


def md_cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def build_guide(sym, results):
    problems, used = check_symptoms(sym, results)
    if problems:
        raise InputError("symptoms.json does not match the repo:\n  " + "\n  ".join(problems))
    by_tool = {t["tool"]: t for t in results["tools"]}
    s = results["summary"]
    L = []
    w = L.append
    w("# Triage guide: from a symptom to the first read-only command")
    w("")
    w("> Generated by `triage/run_selftests.py guide` from `triage/symptoms.json` and "
      "`triage/selftest_results.json`. Do not edit by hand: change the JSON and generate again.")
    w("")
    w(sym["intro"])
    w("")
    w("## Rules while triaging")
    w("")
    for r in sym["rules"]:
        w("- " + r)
    w("")
    w("## Symptom index")
    w("")
    w("| # | Symptom | Run first | Then |")
    w("| --- | --- | --- | --- |")
    for x in sym["symptoms"]:
        then = ", ".join("`%s`" % t["tool"] for t in x["then"]) or "-"
        w("| [%s](#%s) | %s | `%s` | %s |" % (x["id"], x["id"].lower(), md_cell(x["symptom"]),
                                             x["first_tool"], then))
    w("")
    for x in sym["symptoms"]:
        t = by_tool[x["first_tool"]]
        w('<a id="%s"></a>' % x["id"].lower())
        w("## %s. %s" % (x["id"], x["symptom"]))
        w("")
        w("**You see:** " + x["you_see"])
        w("")
        w("**Run first:** [`%s/`](../%s/) (self-test in this repo: %s%s)" % (
            x["first_tool"], x["first_tool"], t["status"],
            ", %d tests" % t["tests_run"] if t["tests_run"] else ""))
        w("")
        w("```bash")
        w(x["first_command"])
        w("```")
        w("")
        w("**Needs:** " + x["needs"])
        w("")
        w("**What the result means:**")
        w("")
        w("| Result | Meaning |")
        w("| --- | --- |")
        for k, v in x["result_means"].items():
            w("| %s | %s |" % (md_cell(k), md_cell(v)))
        w("")
        w("**Next safe action:** " + x["next_safe_action"])
        w("")
        if x["then"]:
            w("**Then, if the first result does not explain it:**")
            w("")
            for n in x["then"]:
                w("- [`%s/`](../%s/): %s" % (n["tool"], n["tool"], n["why"]))
            w("")
        w("**Do not:** " + x["do_not"])
        w("")
    w("## Coverage: every tool in the repo")
    w("")
    w("One row per folder, from `selftest_results.json` (`tools[]`). \"Symptoms\" comes from the "
      "sections above; a tool that no symptom uses must have a reason here or the guide is not generated. "
      "\"File hashed\" is the file the self-test starts from (`selftest_entry`), or the tool's first "
      "script when there is no self-test.")
    w("")
    w("| Tool | Symptoms | Self-test | Tests run | Failed | Seconds | Found by | File hashed | SHA-256 (first 12) |")
    w("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for t in results["tools"]:
        name = t["tool"]
        where = ", ".join(used[name]) if name in used else "none: " + sym["not_for_triage"].get(name, "not mapped")
        sha = (t["selftest_entry_sha256"] or (t["tool_scripts"][0]["sha256"] if t["tool_scripts"] else ""))[:12]
        entry = t["selftest_entry"] or (t["tool_scripts"][0]["file"] if t["tool_scripts"] else "-")
        w("| `%s` | %s | %s | %s | %s | %s | %s | `%s` | `%s` |" % (
            name, md_cell(where), t["status"],
            "-" if t["tests_run"] is None else t["tests_run"],
            "-" if t["tests_failed"] is None else t["tests_failed"],
            "-" if t["duration_s"] is None or t["status"] not in RUN_STATES else "%.2f" % t["duration_s"],
            t["discovery"], entry, sha or "-"))
    w("")
    w("Totals (`summary`): `tools` = %d, `with_selftest_run` = %d, `pass` = %d, `fail` = %d, "
      "`unknown` = %d, `timeout` = %d, `error` = %d, `not_run` = %d, `no_selftest` = %d, "
      "`tests_run_total` = %d, `tests_failed_total` = %d, `tools_that_changed_files` = %d, "
      "`duration_s_total` = %.1f, `overall` = %s." % (
          s["tools"], s["with_selftest_run"], s["pass"], s["fail"], s["unknown"], s["timeout"],
          s["error"], s["not_run"], s["no_selftest"], s["tests_run_total"], s["tests_failed_total"],
          s["tools_that_changed_files"], s["duration_s_total"], s["overall"]))
    w("")
    w("Run at `generated_utc` = %s on `repo_commit` = `%s` (`repo_dirty` = %s), Python %s on %s. "
      "`net_guard`: %s." % (results["generated_utc"], (results["repo_commit"] or "unknown")[:12],
                            str(results["repo_dirty"]).lower(), results["python"],
                            results["platform"], results["net_guard"]))
    w("")
    w("## Gaps")
    w("")
    w("### Tools without a self-test that runs offline")
    w("")
    gaps = [t for t in results["tools"] if t["status"] in ("NOT_RUN", "NO_SELFTEST")]
    if gaps:
        w("| Tool | Status | Reason |")
        w("| --- | --- | --- |")
        for t in gaps:
            w("| `%s` | %s | %s |" % (t["tool"], t["status"], md_cell(t["reason"])))
    else:
        w("None.")
    w("")
    bad = [t for t in results["tools"] if t["status"] in ("FAIL", "UNKNOWN", "TIMEOUT", "ERROR")]
    w("### Self-tests that did not pass in this run")
    w("")
    if bad:
        w("| Tool | Status | Reason |")
        w("| --- | --- | --- |")
        for t in bad:
            w("| `%s` | %s | %s |" % (t["tool"], t["status"], md_cell(t["reason"])))
    else:
        w("None.")
    w("")
    w("### Symptoms this repo has no tool for")
    w("")
    w("| Symptom | Why there is no tool | First look by hand (read-only) |")
    w("| --- | --- | --- |")
    for g in sym.get("uncovered_symptoms", []):
        w("| %s | %s | %s |" % (md_cell(g["symptom"]), md_cell(g["why_no_tool"]),
                                md_cell(g["first_look_by_hand"])))
    w("")
    return "\n".join(L)


def cmd_guide(a):
    results = load_json(a.results, "results")
    sym = load_json(a.symptoms, "symptoms")
    text = build_guide(sym, results)
    with open(a.out, "w") as f:
        f.write(text)
    print("wrote %s: %d symptoms, %d tools, %d lines" % (
        a.out, len(sym["symptoms"]), len(results["tools"]), len(text.splitlines())))
    return 0


# ------------------------------------------------------------------------ main
def main(argv=None):
    here = os.path.dirname(os.path.abspath(__file__))
    repo = os.path.dirname(here)
    ap = argparse.ArgumentParser(description="Run every tool's offline self-test and build the triage guide.")
    ap.add_argument("--version", action="version", version=VERSION)
    sub = ap.add_subparsers(dest="command")
    for name in ("run", "list"):
        p = sub.add_parser(name)
        p.add_argument("--repo", default=repo, help="repo folder (default: the parent of this folder)")
        p.add_argument("--overrides", default=os.path.join(here, "overrides.json"),
                       help="special cases; pass an empty string for none")
        if name == "run":
            p.add_argument("--out", default="selftest_results.json", help="results FILE to write")
            p.add_argument("--log", default="", help="also write every self-test's full output to FILE")
            p.add_argument("--timeout", type=float, default=300.0, help="seconds per tool (default 300)")
            p.add_argument("--python", default=sys.executable, help="interpreter for the self-tests")
            p.add_argument("--only", action="append", default=[], help="run only this tool (repeatable)")
    p = sub.add_parser("guide")
    p.add_argument("--results", default=os.path.join(here, "selftest_results.json"))
    p.add_argument("--symptoms", default=os.path.join(here, "symptoms.json"))
    p.add_argument("--out", default=os.path.join(here, "TRIAGE.md"), help="guide FILE to write")
    p = sub.add_parser("compare")
    p.add_argument("first")
    p.add_argument("second")
    a = ap.parse_args(argv)
    if not a.command:
        ap.print_usage(sys.stderr)
        return 2
    try:
        return {"run": cmd_run, "list": cmd_list, "guide": cmd_guide, "compare": cmd_compare}[a.command](a)
    except InputError as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
