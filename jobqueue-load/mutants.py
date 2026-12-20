#!/usr/bin/env python3
"""Mutation check for the self-test. Each entry changes one comparison, limit, pattern
or guard in a copy of this folder; the self-test must then fail. A mutant that only
makes the tool crash is reported separately (the self-test counts an internal error
as its own failed check). Hand-picked mutants, one at a time, in a temporary folder
that is removed afterwards. Usage: mutants.py [--list-only] [ID ...]"""
import os
import shutil
import signal
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
T, D = "jqload.py", "jobs.json"
OVER = 'return (job["peak_ms"] > 0 and peak > job["peak_ms"]) or (job["avg_ms"] > 0 and avg > job["avg_ms"])'
MUTANTS = [
    ("M01", T, "if isinstance(value, bool) or not isinstance(value, int) or value < 0:", "if isinstance(value, bool) or not isinstance(value, int):"),
    ("M02", T, "if isinstance(value, bool) or not isinstance(value, int) or value < 0:", "if not isinstance(value, int) or value < 0:"),
    ("M03", T, "if isinstance(value, bool) or not isinstance(value, (int, float)):", "if not isinstance(value, (int, float)):"),
    ("M04", T, 'if isinstance(doc, dict) and isinstance(doc.get("result"), dict):', "if False:"),
    ("M05", T, 'if isinstance(doc, dict) and isinstance(doc.get("info"), dict):', "if False:"),
    ("M06", T, "if threads is None or threads < 1:", "if threads is None:"),
    ("M07", T, 'if not isinstance(entry, dict) or not isinstance(entry.get("job_type"), str):', "if not isinstance(entry, dict):"),
    ("M08", T, "if field in entry and count(entry[field]) is None:", "if False:"),
    ("M09", T, OVER, OVER.replace('peak > job["peak_ms"]', 'peak >= job["peak_ms"]')),
    ("M10", T, OVER, OVER.replace('avg > job["avg_ms"]', 'avg >= job["avg_ms"]')),
    ("M11", T, OVER, OVER.replace('job["peak_ms"] > 0 and ', "")),
    ("M12", T, OVER, OVER.replace('job["avg_ms"] > 0 and ', "")),
    ("M13", T, OVER, OVER.replace(") or (", ") and (")),
    ("M14", T, 'avg, peak = entry.get("avg_time", 0), entry.get("peak_time", 0)', 'peak, avg = entry.get("avg_time", 0), entry.get("peak_time", 0)'),
    ("M15", T, 'unknown = sorted(e["job_type"] for e in entries if e["job_type"] not in table)', "unknown = []"),
    ("M16", T, '(e.get("over_target") is True) != is_over', '(e.get("over_target") is not None) != is_over'),
    ("M17", T, 'if (e.get("over_target") is True) != is_over(e, table[e["job_type"]]))', "if False)"),
    ("M18", T, 'waiting = {e["job_type"]: e["waiting"] for e in entries if', 'waiting = {e["job_type"]: e["waiting"] for e in known if'),
    ("M19", T, 'if limit == 0 and (e.get("waiting", 0) > 0 or e.get("in_progress", 0) > 0):', 'if limit == 0 and (e.get("waiting", 0) > 0):'),
    ("M20", T, 'if limit == 0 and (e.get("waiting", 0) > 0 or e.get("in_progress", 0) > 0):', 'if limit == 0 and (e.get("in_progress", 0) > 0):'),
    ("M21", T, 'elif limit not in (0, "max") and e.get("in_progress", 0) > limit:', 'elif limit not in (0, "max") and e.get("in_progress", 0) >= limit:'),
    ("M22", T, '"waiting_max": max(waiting.values(), default=0),', '"waiting_max": sum(waiting.values()),'),
    ("M23", T, 'worst >= lim["waiting_high"]', 'worst > lim["waiting_high"]'),
    ("M24", T, 'worst >= lim["waiting_warn"]', 'worst > lim["waiting_warn"]'),
    ("M25", T, 'cur = min(cur + cur // data["fee"]["inc_fraction"], top)', 'cur = min(cur + cur / data["fee"]["inc_fraction"], top)'),
    ("M26", T, "while cur < fee and cur < top:", "while cur <= fee and cur < top:"),
    ("M27", T, 'seconds = steps + data["fee"]["raise_after_checks"] - 1', "seconds = steps"),
    ("M28", T, "if factor is None or factor < 1:", "if factor is None:"),
    ("M29", T, "if local is None or local <= 1:", "if local is None or local < 1:"),
    ("M30", T, 'grade = "HIGH" if local >= data["limits"]["local_factor_high"] else "WARN"', 'grade = "HIGH" if local > data["limits"]["local_factor_high"] else "WARN"'),
    ("M31", T, "    if factor > 1:", "    if factor > 2:"),
    ("M32", T, "    if factor > 1:", "    if factor >= 1:"),
    ("M33", T, "raised = [name for name in OTHER_FACTORS if number(info.get(name)) is not None and info[name] > 1]", "raised = []"),
    ("M34", T, 'return ["io_latency", "WARN" if value >= limit else "OK",', 'return ["io_latency", "WARN" if value > limit else "OK",'),
    ("M35", T, 'if not (isinstance(raw, str) and re.fullmatch(r"\\d+", raw)):', 'if not (isinstance(raw, str) and re.fullmatch(r"-?\\d+", raw)):'),
    ("M36", T, 'if not (isinstance(raw, str) and re.fullmatch(r"\\d+", raw)):', 'if not re.fullmatch(r"\\d+", str(raw)):'),
    ("M37", T, "if int(raw) > 0:", "if int(raw) > 1:"),
    ("M38", T, 'run: (\\d+)ms wait: (\\d+)ms$")', 'run: (\\d+)(?:ms)? wait: (\\d+)(?:ms)?$")'),
    ("M39", T, 'SLOW = re.compile(r"^\\S+ \\S+ UTC LoadMonitor:', 'SLOW = re.compile(r"^.*LoadMonitor:'),
    ("M40", T, "LoadMonitor:(NFO|WRN) Job:", "LoadMonitor:(NFO|WRN|DBG) Job:"),
    ("M41", T, 'log["slow_nfo" if match.group(1) == "NFO" else "slow_wrn"] += 1', 'log["slow_wrn" if match.group(1) == "NFO" else "slow_nfo"] += 1'),
    ("M42", T, "total = int(match.group(3)) + int(match.group(4))", "total = int(match.group(3))"),
    ("M43", T, 'grade = "HIGH" if log["slow_wrn"] >= high else', 'grade = "HIGH" if log["slow_wrn"] > high else'),
    ("M44", T, 'else "WARN" if log["slow_wrn"] > 0 else "OK"', 'else "WARN" if (log["slow_wrn"] + log["slow_nfo"]) > 0 else "OK"'),
    ("M45", T, 'Server stalled for (\\d+) seconds\\.$")', 'Server stalled for (\\d+) seconds\\.?$")'),
    ("M46", T, 'STALL = re.compile(r"^\\S+ \\S+ UTC LoadManager:(WRN|FTL)', 'STALL = re.compile(r"^\\S+ \\S+ UTC \\w+:(WRN|FTL)'),
    ("M47", T, 'log["stall_max_s"] = max(log["stall_max_s"], int(match.group(2)))', 'log["stall_max_s"] = int(match.group(2))'),
    ("M48", T, 'log["stall_fatal"] += 1 if match.group(1) == "FTL" else 0', 'log["stall_fatal"] += 1'),
    ("M49", T, 'if log["stall_lines"] or log["abort_lines"]:', 'if log["stall_lines"]:'),
    ("M50", T, 'out.append(["fee_raise_lines", "WARN" if log["fee_raise_lines"] else "OK",', 'out.append(["fee_raise_lines", "OK",'),
    ("M51", T, 'out.append(["io_latency_lines", "WARN" if log["io_latency_lines"] else "OK",', 'out.append(["io_latency_lines", "OK",'),
    ("M52", T, 'io_service latency = (\\d+)$")', 'io_service latency = (\\d+)")'),
    ("M53", T, 'log["io_latency_max_ms"] = max(log["io_latency_max_ms"], int(match.group(1)))', 'log["io_latency_max_ms"] = int(match.group(1))'),
    ("M55", T, 'if "Load" not in line and "io_service" not in line:', 'if "Load" not in line:'),
    ("M56", T, 'ORDER = {"OK": 0, "N/A": 0, "UNKNOWN": 1, "WARN": 2, "HIGH": 3}', 'ORDER = {"OK": 0, "N/A": 0, "UNKNOWN": 2, "WARN": 1, "HIGH": 3}'),
    ("M57", T, 'ORDER = {"OK": 0, "N/A": 0, "UNKNOWN": 1, "WARN": 2, "HIGH": 3}', 'ORDER = {"OK": 0, "N/A": 0, "UNKNOWN": 4, "WARN": 2, "HIGH": 3}'),
    ("M58", T, 'EXIT = {"OK": 0, "WARN": 1, "HIGH": 2, "UNKNOWN": 3}', 'EXIT = {"OK": 0, "WARN": 2, "HIGH": 1, "UNKNOWN": 3}'),
    ("M59", T, 'KEEP = ["build_version", "server_state",', 'KEEP = ["build_version", "server_state", "pubkey_node",'),
    ("M60", T, "        counts -= (counts + 3) // 4", "        counts -= counts // 4"),
    ("M61", T, "        events -= (events + 3) // 4", "        events -= events // 4"),
    ("M62", T, "                peak_sum = max(peak_sum, events * latency * 4)", "                pass"),
    ("M63", T, '"avg_time": avg_sum // (events * 4) if events else 0,', '"avg_time": avg_sum // events if events else 0,'),
    ("M64", T, '"per_second": counts // 4,', '"per_second": counts,'),
    ("M66", T, 'if got != ref["expect"]:', "if False:"),
    ("M67", T, "    if extra:", "    if False:"),
    ("M68", T, 'if in_source.get(job["name"]) != want:', 'if job["name"] not in in_source:'),
    ("M69", T, 'limit = "max" if match.group(3) == "maxLimit" else int(match.group(3))', 'limit = "max" if match.group(3) == "maxLimit" else 0'),
    ("M70", T, 'if 0 < ref["line"] <= len(text) else "(no such line)"', 'if 0 < ref["line"] <= len(text) else ref["expect"]'),
    ("D01", D, '"waiting_warn": 50,', '"waiting_warn": 51,'),
    ("D02", D, '"waiting_high": 500,', '"waiting_high": 499,'),
    ("D03", D, '"local_factor_high": 4,', '"local_factor_high": 5,'),
    ("D04", D, '"io_latency_warn_ms": 500,', '"io_latency_warn_ms": 501,'),
    ("D05", D, '"slow_wrn_lines_high": 10', '"slow_wrn_lines_high": 11'),
    ("D06", D, '"fee": {"normal": 256,', '"fee": {"normal": 257,'),
    ("D07", D, '"inc_fraction": 4,', '"inc_fraction": 5,'),
    ("D08", D, '"raise_after_checks": 2}', '"raise_after_checks": 1}'),
    ("D09", D, '"max_multiple": 1000000,', '"max_multiple": 1,'),
    ("D10", D, '"name": "trustedValidation", "limit": "max", "avg_ms": 500,', '"name": "trustedValidation", "limit": "max", "avg_ms": 501,'),
    ("D11", D, '"name": "trustedValidation", "limit": "max", "avg_ms": 500, "peak_ms": 1500,', '"name": "trustedValidation", "limit": "max", "avg_ms": 500, "peak_ms": 1501,'),
    ("D12", D, '"name": "heartbeat", "limit": 1, "avg_ms": 999,', '"name": "heartbeat", "limit": 1, "avg_ms": 1000,'),
    ("D13", D, '"name": "publishAcqLedger", "limit": 2, "avg_ms": 10000, "peak_ms": 15000,', '"name": "publishAcqLedger", "limit": 2, "avg_ms": 10000, "peak_ms": 15001,'),
    ("D14", D, '"name": "ledgerData", "limit": 3,', '"name": "ledgerData", "limit": 4,'),
    ("D15", D, '"name": "peerCommand", "limit": 0,', '"name": "peerCommand", "limit": 1,'),
    ("D16", D, '"name": "sweep", "limit": 1,', '"name": "sweeps", "limit": 1,'),
    ("D17", D, '"name": "ledgerData", "limit": 3, "avg_ms": 0, "peak_ms": 0,', '"name": "ledgerData", "limit": 3, "avg_ms": 0, "peak_ms": 1,'),
]
TMP = None


def cleanup():
    if TMP and os.path.isdir(TMP) and os.path.basename(TMP).startswith("jqload-mutants-"):
        shutil.rmtree(TMP, ignore_errors=True)


def on_signal(signum, _frame):
    cleanup()
    sys.exit(128 + signum)


def main():
    global TMP
    args = sys.argv[1:]
    list_only = "--list-only" in args
    wanted = {a for a in args if a != "--list-only"}
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, on_signal)
    TMP = tempfile.mkdtemp(prefix="jqload-mutants-")
    parent = os.getppid()
    killed = crashed = survived = notfound = 0
    try:
        for mid, name, old, new in MUTANTS:
            if wanted and mid not in wanted:
                continue
            if os.getppid() != parent:  # the session that started this run is gone
                break
            with open(os.path.join(HERE, name), encoding="utf-8") as fh:
                text = fh.read()
            if text.count(old) != 1 or old == new:
                notfound += 1
                print("%s NOT FOUND (%d matches) in %s" % (mid, text.count(old), name), flush=True)
                continue
            if list_only:
                continue
            work = os.path.join(TMP, mid)
            shutil.copytree(HERE, work, ignore=shutil.ignore_patterns("sample-run", "run-*", "__pycache__"))
            with open(os.path.join(work, name), "w", encoding="utf-8") as fh:
                fh.write(text.replace(old, new))
            if name == D:  # the reference follows the data file, as it would after a real edit
                ref = subprocess.run([sys.executable, os.path.join(work, T), "reference"],
                                     capture_output=True, text=True, timeout=60)
                with open(os.path.join(work, "REFERENCE.md"), "w", encoding="utf-8") as fh:
                    fh.write(ref.stdout)
            proc = subprocess.run([sys.executable, os.path.join(work, "selftest.py")],
                                  capture_output=True, text=True, timeout=300)
            failed = [ln for ln in proc.stdout.split("\n") if ln.startswith("FAILED: ")]
            only_crash = bool(failed) and all("internal error" in ln for ln in failed)
            if proc.returncode == 0:
                survived += 1
                verdict = "SURVIVED"
            elif only_crash or not failed:
                crashed += 1
                verdict = "KILLED-BY-CRASH"
            else:
                killed += 1
                verdict = "KILLED"
            print("%s %-15s %s: %s -> %s | failed checks: %d | first: %s" % (
                mid, verdict, name, old.strip()[:60], new.strip()[:60], len(failed),
                failed[0][8:140] if failed else "-"), flush=True)
            shutil.rmtree(work, ignore_errors=True)
    finally:
        cleanup()
    total = killed + crashed + survived + notfound
    if list_only:
        print("mutants: %d listed, %d not found exactly once" % (len(MUTANTS), notfound))
        return 1 if notfound else 0
    print("mutants: %d run, %d killed by a failed check, %d killed only by a crash, %d survived, %d not found"
          % (total, killed, crashed, survived, notfound))
    return 0 if survived == 0 and notfound == 0 and crashed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
