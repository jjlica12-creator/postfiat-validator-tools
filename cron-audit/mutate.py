#!/usr/bin/env python3
"""mutate.py - apply each change listed in mutants.txt to a copy of cronaudit.py
and run selftest.py against the copy. A change the self-test does not notice is
printed as SURVIVED. Copies live in a temporary folder that is removed at the end."""
import sys
sys.dont_write_bytecode = True
import os
import shutil
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, "cronaudit.py")).read()
tmp = tempfile.mkdtemp(prefix="cronaudit-mutants-")
tally = {}
try:
    for line in open(os.path.join(HERE, "mutants.txt")):
        line = line.rstrip("\n")
        if not line or line.startswith("#"):
            continue
        name, occ, old, new = line.split("@@")
        old = old.replace("\\n", "\n").replace("\\\\", "\\")
        new = new.replace("\\n", "\n").replace("\\\\", "\\")
        k = int(occ)
        pos = -1
        for _ in range(k):
            pos = src.find(old, pos + 1)
            if pos < 0:
                break
        if pos < 0 or old == new:
            result = "NOT-APPLIED"
        else:
            path = os.path.join(tmp, "cronaudit.py")
            with open(path, "w") as f:
                f.write(src[:pos] + new + src[pos + len(old):])
            env = dict(os.environ, CRONAUDIT_MODULE=path)
            try:
                r = subprocess.run([sys.executable, os.path.join(HERE, "selftest.py"), "--quiet"], env=env,
                                   capture_output=True, text=True, timeout=60)
                last = r.stdout.strip().split("\n")[-1] if r.stdout.strip() else ""
                if not last.startswith("selftest:"):
                    result = "STOPPED"
                else:
                    result = "KILLED" if r.returncode != 0 else "SURVIVED"
            except subprocess.TimeoutExpired:
                result = "STOPPED"
        tally[result] = tally.get(result, 0) + 1
        print("%-12s %s" % (result, name))
finally:
    if os.path.basename(tmp).startswith("cronaudit-mutants-"):
        shutil.rmtree(tmp)
print("mutants: " + ", ".join("%d %s" % (tally[k], k) for k in sorted(tally)))
sys.exit(0 if set(tally) <= {"KILLED"} else 1)
