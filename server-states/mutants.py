#!/usr/bin/env python3
"""Mutation check for the self-test. Each entry changes one comparison, limit or
guard in a copy of this folder; the self-test must then fail. A mutant that only
makes the tool crash is reported separately (the self-test counts an internal
error as its own failed check). Hand-picked mutants, one at a time, in a
temporary folder that is removed afterwards. Usage: mutants.py [ID ...]"""
import os
import shutil
import signal
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
T, D = "statecheck.py", "states.json"
MUTANTS = [
    ("M01", T, 'isinstance(value, str) and re.fullmatch(r"\\d+", value)', 'isinstance(value, str) and re.fullmatch(r"-?\\d+", value)'),
    ("M02", T, "return value if value >= 0 else None", "return value"),
    ("M03", T, 'if isinstance(doc.get("result"), dict):', "if False:"),
    ("M04", T, 'if rate <= Fraction(lim["per_day_ok"]):', 'if rate < Fraction(lim["per_day_ok"]):'),
    ("M05", T, 'elif rate <= Fraction(lim["per_day_warn"]):', 'elif rate < Fraction(lim["per_day_warn"]):'),
    ("M06", T, "days = max(Fraction(total_us, US_PER_DAY), Fraction(1))", "days = Fraction(total_us, US_PER_DAY)"),
    ("M07", T, 'if before == "proposing" and after != "proposing":', 'if after != "proposing":'),
    ("M08", T, 'elif before != "proposing" and after == "proposing":', 'elif after == "proposing":'),
    ("M09", T, 'r"before=(\\w+), after=(\\w+)\\s*$")', 'r"before=(\\w+), after=(\\w+)")'),
    ("M10", T, 'r"LedgerConsensus:NFO Consensus mode change "', 'r".*Consensus mode change "'),
    ("M11", T, "if state in FULL_LABELS:\n        mode = \"full\"", "if state == \"full\":\n        mode = \"full\""),
    ("M12", T, 'good = ["proposing"] if role == "validator" else FULL_LABELS', "good = FULL_LABELS"),
    ("M13", T, 'good = ["proposing"] if role == "validator" else FULL_LABELS', 'good = ["proposing"]'),
    ("M14", T, 'elif stretch > lim["not_full_fail_s"] * 10 ** 6:', 'elif stretch >= lim["not_full_fail_s"] * 10 ** 6:'),
    ("M15", T, 'if isync <= lim["initial_sync_ok_s"] * 10 ** 6:', 'if isync < lim["initial_sync_ok_s"] * 10 ** 6:'),
    ("M16", T, 'if total > lim["never_full_fail_s"] * 10 ** 6:', 'if total >= lim["never_full_fail_s"] * 10 ** 6:'),
    ("M17", T, 'exits = trans["full"] - (1 if mode == "full" else 0)', 'exits = trans["full"] - 1'),
    ("M18", T, 'exits = trans["full"] - (1 if mode == "full" else 0)', 'exits = trans["full"]'),
    ("M19", T, "if isync is None or total <= isync:", "if isync is None:"),
    ("M20", T, 'share = min(Fraction(dur["full"] * 100, total - isync), Fraction(100))', 'share = min(Fraction(dur["full"] * 100, total), Fraction(100))'),
    ("M21", T, 'if share >= Fraction(lim["full_share_ok_pct"]):', 'if share > Fraction(lim["full_share_ok_pct"]):'),
    ("M22", T, 'elif share >= Fraction(lim["full_share_warn_pct"]):', 'elif share > Fraction(lim["full_share_warn_pct"]):'),
    ("M23", T, 'drops = trans["disconnected"] - 1', 'drops = trans["disconnected"]'),
    ("M24", T, 'if abs(Fraction(total, 10 ** 6) - uptime) > lim["uptime_tolerance_s"]:', 'if abs(Fraction(total, 10 ** 6) - uptime) >= lim["uptime_tolerance_s"]:'),
    ("M25", T, 'if abs(Fraction(total, 10 ** 6) - uptime) > lim["uptime_tolerance_s"]:', 'if (Fraction(total, 10 ** 6) - uptime) > lim["uptime_tolerance_s"]:'),
    ("M26", T, "and stretch > dur[mode]:", "and stretch > total:"),
    ("M27", T, "if mode is not None and trans[mode] < 1:", "if False:"),
    ("M28", T, 'if trans["disconnected"] < 1:', "if False:"),
    ("M29", T, 'if isync is not None and (trans["full"] < 1 or isync > total):', "if isync is not None and (isync > total):"),
    ("M30", T, 'if isync is not None and (trans["full"] < 1 or isync > total):', 'if isync is not None and (trans["full"] < 1):'),
    ("M31", T, 'if isync is None and trans["full"] > 0:', "if False:"),
    ("M32", T, 'fig["log"]["span_s"] = (last - first)', 'fig["log"]["span_s"] = (now - first)'),
    ("M33", T, 'fig["log"]["since_last_exit_s"] = (now - exit_at)', 'fig["log"]["since_last_exit_s"] = (now - last)'),
    ("M34", T, 'if role != "validator":\n        return ["proposing_exits_in_log", "N/A"', 'if False:\n        return ["proposing_exits_in_log", "N/A"'),
    ("M35", T, 'if log["mode_lines"] == 0:\n        return', "if False:\n        return"),
    ("M36", T, 'if log["exits"] == 0:\n        return', 'if log["exits"] <= 1:\n        return'),
    ("M37", T, 'if log["exits"] > lim["log_exits_fail_over"]:', 'if log["exits"] >= lim["log_exits_fail_over"]:'),
    ("M38", T, 'ORDER = {"OK": 0, "N/A": 0, "UNKNOWN": 1, "WARN": 2, "FAIL": 3}', 'ORDER = {"OK": 0, "N/A": 0, "UNKNOWN": 2, "WARN": 1, "FAIL": 3}'),
    ("M39", T, 'EXIT = {"OK": 0, "WARN": 1, "FAIL": 2, "UNKNOWN": 3}', 'EXIT = {"OK": 0, "WARN": 2, "FAIL": 1, "UNKNOWN": 3}'),
    ("M40", T, 'KEEP = ["build_version", "server_state",', 'KEEP = ["build_version", "server_state", "pubkey_node",'),
    ("M59", T, 'share = min(Fraction(dur["full"] * 100, total - isync), Fraction(100))', 'share = Fraction(dur["full"] * 100, total - isync)'),
    ("M60", T, 'secs(max(total - isync - dur["full"], 0))', 'secs(total - isync - dur["full"])'),
    ("M41", D, '"not_full_fail_s": 300,', '"not_full_fail_s": 301,'),
    ("M42", D, '"not_full_fail_s": 300,', '"not_full_fail_s": 299,'),
    ("M43", D, '"initial_sync_ok_s": 600,', '"initial_sync_ok_s": 601,'),
    ("M44", D, '"initial_sync_ok_s": 600,', '"initial_sync_ok_s": 599,'),
    ("M45", D, '"never_full_fail_s": 1800,', '"never_full_fail_s": 1801,'),
    ("M46", D, '"never_full_fail_s": 1800,', '"never_full_fail_s": 1799,'),
    ("M47", D, '"per_day_ok": "0.1",', '"per_day_ok": "0.11",'),
    ("M48", D, '"per_day_ok": "0.1",', '"per_day_ok": "0.09",'),
    ("M49", D, '"per_day_warn": "2",', '"per_day_warn": "3",'),
    ("M50", D, '"per_day_warn": "2",', '"per_day_warn": "1",'),
    ("M51", D, '"full_share_ok_pct": "99.9",', '"full_share_ok_pct": "99.91",'),
    ("M52", D, '"full_share_ok_pct": "99.9",', '"full_share_ok_pct": "99.89",'),
    ("M53", D, '"full_share_warn_pct": "99",', '"full_share_warn_pct": "99.01",'),
    ("M54", D, '"full_share_warn_pct": "99",', '"full_share_warn_pct": "98.99",'),
    ("M55", D, '"uptime_tolerance_s": 5,', '"uptime_tolerance_s": 6,'),
    ("M56", D, '"uptime_tolerance_s": 5,', '"uptime_tolerance_s": 4,'),
    ("M57", D, '"log_exits_fail_over": 5', '"log_exits_fail_over": 6'),
    ("M58", D, '"log_exits_fail_over": 5', '"log_exits_fail_over": 4'),
]
TMP = None


def cleanup():
    if TMP and os.path.isdir(TMP) and os.path.basename(TMP).startswith("statecheck-mutants-"):
        shutil.rmtree(TMP, ignore_errors=True)


def on_signal(signum, _frame):
    cleanup()
    sys.exit(128 + signum)


def main():
    global TMP
    wanted = set(sys.argv[1:])
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, on_signal)
    TMP = tempfile.mkdtemp(prefix="statecheck-mutants-")
    killed = crashed = survived = notfound = 0
    try:
        for mid, name, old, new in MUTANTS:
            if wanted and mid not in wanted:
                continue
            work = os.path.join(TMP, mid)
            shutil.copytree(HERE, work, ignore=shutil.ignore_patterns("sample-run", "run-*", "__pycache__"))
            path = os.path.join(work, name)
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            if text.count(old) != 1:
                notfound += 1
                print("%s NOT FOUND (%d matches) in %s" % (mid, text.count(old), name))
                continue
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text.replace(old, new))
            if name == D:  # the reference follows the data file, as it would after a real edit
                ref = subprocess.run([sys.executable, os.path.join(work, T), "reference"],
                                     capture_output=True, text=True, timeout=60)
                with open(os.path.join(work, "REFERENCE.md"), "w", encoding="utf-8") as fh:
                    fh.write(ref.stdout)
            proc = subprocess.run([sys.executable, os.path.join(work, "selftest.py")],
                                  capture_output=True, text=True, timeout=300)
            failed = [ln for ln in proc.stdout.split("\n") if ln.startswith("FAILED: ")]
            crash = any("internal error" in ln for ln in failed)
            if proc.returncode == 0:
                survived += 1
                verdict = "SURVIVED"
            elif crash:
                crashed += 1
                verdict = "KILLED-BY-CRASH"
            else:
                killed += 1
                verdict = "KILLED"
            print("%s %-15s %s: %s -> %s | first failed check: %s" % (
                mid, verdict, name, old.split("\n")[0][:60], new.split("\n")[0][:60],
                failed[0][8:150] if failed else "-"), flush=True)
            shutil.rmtree(work, ignore_errors=True)
    finally:
        cleanup()
    total = killed + crashed + survived + notfound
    print("mutants: %d run, %d killed by a failed check, %d killed only by a crash, %d survived, %d not found"
          % (total, killed, crashed, survived, notfound))
    return 0 if survived == 0 and notfound == 0 and crashed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
