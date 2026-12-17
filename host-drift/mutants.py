#!/usr/bin/env python3
"""mutants.py - break host_drift.py on purpose, one rule at a time, and check that
selftest.py notices. Each mutant is one text replacement in a temp copy of the tool.
A mutant counts as KILLED only when at least one case FAILs by assertion; a case that
fails with CRASH is shown separately. Exit 0 = every mutant killed by an assertion.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FILE_F = '"file": ["type", "sha256", "link_target", "mode", "uid", "gid"]'
SEC_F = '"secret": ["type", "mode", "uid", "gid", "size", "mtime_ns"]'

MUTANTS = [
    ("M01_unlistable_group_ignored", "if not groups_ok:", "if False:"),
    ("M02_unreadable_not_unknown", 'NOT_OK = ("unreadable", "unknown")', 'NOT_OK = ("unknown",)'),
    ("M03_failed_fact_not_unknown", 'NOT_OK = ("unreadable", "unknown")', 'NOT_OK = ("unreadable",)'),
    ("M04_absent_in_both_unchanged", 'return "UNKNOWN", ["absent-in-both"]', 'return "UNCHANGED", []'),
    ("M05_added_hidden", 'return "ADDED", []', 'return "UNCHANGED", []'),
    ("M06_removed_hidden", 'return "REMOVED", []', 'return "UNCHANGED", []'),
    ("M07_file_content_not_compared", FILE_F, '"file": ["type", "link_target", "mode", "uid", "gid"]'),
    ("M08_link_target_not_compared", FILE_F, '"file": ["type", "sha256", "mode", "uid", "gid"]'),
    ("M09_file_mode_not_compared", FILE_F, '"file": ["type", "sha256", "link_target", "uid", "gid"]'),
    ("M10_file_owner_not_compared", FILE_F, '"file": ["type", "sha256", "link_target", "mode", "gid"]'),
    ("M11_secret_mode_not_compared", SEC_F, '"secret": ["type", "uid", "gid", "size", "mtime_ns"]'),
    ("M12_secret_size_not_compared", SEC_F, '"secret": ["type", "mode", "uid", "gid", "mtime_ns"]'),
    ("M13_secret_mtime_not_compared", SEC_F, '"secret": ["type", "mode", "uid", "gid", "size"]'),
    ("M14_secret_group_not_compared", SEC_F, '"secret": ["type", "mode", "uid", "size", "mtime_ns"]'),
    ("M15_fact_value_not_compared", '"fact": ["value"]', '"fact": []'),
    ("M16_secret_content_hashed", "    if secret:\n        return item", "    if False:\n        return item"),
    ("M17_env_values_recorded", 'return sorted(e.split("=", 1)[0] for e in env_list)', "return sorted(env_list)"),
    ("M18_drift_exit_zero", "rc = 1 if drift else (2 if unknown else 0)", "rc = 0 if drift else (2 if unknown else 0)"),
    ("M19_unknown_exit_zero", "rc = 1 if drift else (2 if unknown else 0)", "rc = 1 if drift else 0"),
    ("M20_group_row_always_unchanged", 'gstatus = "UNCHANGED" if ok else "UNKNOWN"', 'gstatus = "UNCHANGED"'),
    ("M21_secret_also_hashed_by_glob",
     "            if path in secret_paths:\n                continue\n            it = collect_file(root, path, False)",
     "            it = collect_file(root, path, False)"),
    ("M22_config_mismatch_accepted", 'if base.get("config") != cur.get("config"):', "if False:"),
    ("M23_baseline_overwritten", "if os.path.exists(target):", "if False:"),
    ("M24_unlistable_dir_reads_as_empty", "return [], type(e).__name__", "return [], None"),
    ("M25_missing_inspect_field_reads_as_null",
     'items["fact:" + fact] = {"kind": "fact", "state": "unknown", "error": "field missing"}',
     'items["fact:" + fact] = {"kind": "fact", "state": "ok", "value": None}'),
    ("M26_missing_file_reads_as_present",
     '        item["state"] = "absent"\n        return item', '        item["state"] = "ok"\n        return item'),
]


def main():
    src = open(os.path.join(HERE, "host_drift.py")).read()
    killed = survived = crash_only = 0
    print("mutation run: %d mutants against selftest.py" % len(MUTANTS))
    for name, old, new in MUTANTS:
        if src.count(old) != 1:
            print("ERROR %s: pattern found %d times (must be exactly 1)" % (name, src.count(old)))
            return 2
        T = tempfile.mkdtemp(prefix="hostdrift-mutant-")
        try:
            path = os.path.join(T, "host_drift.py")
            with open(path, "w") as f:
                f.write(src.replace(old, new))
            env = dict(os.environ, HOST_DRIFT_SCRIPT=path)
            p = subprocess.run([sys.executable, os.path.join(HERE, "selftest.py")], env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
            lines = p.stdout.decode("utf-8", "replace").splitlines()
            fails = [l for l in lines if l.startswith("FAIL ")]
            asserted = [l.split(":", 1)[0][5:] for l in fails if ": CRASH " not in l]
            crashed = [l.split(":", 1)[0][5:] for l in fails if ": CRASH " in l]
            if asserted:
                killed += 1
                first = [l for l in fails if ": CRASH " not in l][0]
                print("KILLED   %s: selftest exit %d; %d case(s) failed by assertion: %s%s" % (
                    name, p.returncode, len(asserted), ", ".join(asserted),
                    ("; crashed: " + ", ".join(crashed)) if crashed else ""))
                print("           first: %s" % first[:230])
            elif crashed or p.returncode != 0:
                crash_only += 1
                print("CRASHONLY %s: selftest exit %d; no assertion failed; %s" % (
                    name, p.returncode, ", ".join(crashed) or lines[-1:]))
            else:
                survived += 1
                print("SURVIVED %s" % name)
        finally:
            shutil.rmtree(T, ignore_errors=True)
    print("RESULT: %d killed by assertion, %d crash-only, %d survived, of %d" % (
        killed, crash_only, survived, len(MUTANTS)))
    return 0 if killed == len(MUTANTS) else 1


if __name__ == "__main__":
    sys.exit(main())
