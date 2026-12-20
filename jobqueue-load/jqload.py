#!/usr/bin/env python3
"""jqload.py - reference and checker for a Post Fiat node's job queue and load figures.

  jqload.py reference                 print REFERENCE.md, generated from jobs.json
  jqload.py extract RAW.json          keep only the load-related fields of a server_info reply
  jqload.py check FILE [--log LOG] [--json OUT]
                                      grade a saved admin server_info reply (and a log excerpt)
  jqload.py model --rate N --latency MS [--seconds S] [--stop-after K]
                                      replay the node's decaying counters for a steady stream of jobs
  jqload.py refs DIR | --fetch        compare every citation in jobs.json with the source files

Read-only: it reads files and prints. Python 3 standard library only.
Exit code of check: 0 OK, 1 WARN, 2 HIGH, 3 UNKNOWN (the reply could not be graded)."""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ORDER = {"OK": 0, "N/A": 0, "UNKNOWN": 1, "WARN": 2, "HIGH": 3}
EXIT = {"OK": 0, "WARN": 1, "HIGH": 2, "UNKNOWN": 3}
KEEP = ["build_version", "server_state", "uptime", "time", "load", "load_factor",
        "load_factor_server", "load_factor_local", "load_factor_net", "load_factor_cluster",
        "load_factor_fee_escalation", "load_factor_fee_queue", "io_latency_ms", "jq_trans_overflow"]
COUNT_FIELDS = ["waiting", "per_second", "peak_time", "avg_time", "in_progress"]
OTHER_FACTORS = ["load_factor_net", "load_factor_cluster", "load_factor_fee_escalation",
                 "load_factor_fee_queue", "load_factor_server"]
SLOW = re.compile(r"^\S+ \S+ UTC LoadMonitor:(NFO|WRN) Job: (.*) run: (\d+)ms wait: (\d+)ms$")
STALL = re.compile(r"^\S+ \S+ UTC LoadManager:(WRN|FTL) Server stalled for (\d+) seconds\.$")
ABORT = re.compile(r"^\S+ \S+ UTC LoadManager:FTL LogicError: Fatal server stall detected")
RAISE = re.compile(r"^\S+ \S+ UTC LoadManager:NFO Raising local fee \(JQ overload\): ")
IOLAT = re.compile(r"^\S+ \S+ UTC Application:WRN io_service latency = (\d+)$")


def load_data(path=None):
    with open(path or os.path.join(HERE, "jobs.json"), encoding="utf-8") as fh:
        return json.load(fh)


def count(value):
    """A non-negative whole number, or None. true/false are not numbers here."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def info_of(doc):
    """Accept the raw RPC reply, its result, or the info object itself."""
    if isinstance(doc, dict) and isinstance(doc.get("result"), dict):
        doc = doc["result"]
    if isinstance(doc, dict) and isinstance(doc.get("info"), dict):
        doc = doc["info"]
    return doc if isinstance(doc, dict) else {}


# ---------------------------------------------------------------- rules on the reply

def rule_reply(info):
    """Is there a usable load section? Returns (rule, entries or None)."""
    load = info.get("load")
    if not isinstance(load, dict) or not isinstance(load.get("job_types"), list):
        return ["reply", "UNKNOWN", "no load.job_types: server_info must be asked on the admin port"], None
    threads = count(load.get("threads"))
    if threads is None or threads < 1:
        return ["reply", "UNKNOWN", "load.threads is not a positive whole number: %r" % (load.get("threads"),)], None
    for entry in load["job_types"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("job_type"), str):
            return ["reply", "UNKNOWN", "a job_types entry has no job_type name"], None
        for field in COUNT_FIELDS:
            if field in entry and count(entry[field]) is None:
                return ["reply", "UNKNOWN", "%s.%s is not a non-negative whole number: %r"
                        % (entry["job_type"], field, entry[field])], None
    return ["reply", "OK", "%d job types listed, %d worker threads" % (len(load["job_types"]), threads)], load["job_types"]


def is_over(entry, job):
    """The node's own rule: a target of 0 means no target; over means strictly above."""
    avg, peak = entry.get("avg_time", 0), entry.get("peak_time", 0)
    return (job["peak_ms"] > 0 and peak > job["peak_ms"]) or (job["avg_ms"] > 0 and avg > job["avg_ms"])


def rules_jobs(entries, data, fig):
    table = {job["name"]: job for job in data["job_types"]}
    lim = data["limits"]
    unknown = sorted(e["job_type"] for e in entries if e["job_type"] not in table)
    known = [e for e in entries if e["job_type"] in table]
    over = sorted(e["job_type"] for e in known if is_over(e, table[e["job_type"]]))
    flag_diff = sorted(e["job_type"] for e in known
                       if (e.get("over_target") is True) != is_over(e, table[e["job_type"]]))
    waiting = {e["job_type"]: e["waiting"] for e in entries if e.get("waiting", 0) > 0}
    odd = []
    for e in known:
        limit = table[e["job_type"]]["limit"]
        if limit == 0 and (e.get("waiting", 0) > 0 or e.get("in_progress", 0) > 0):
            odd.append("%s is a timing-only type but reports queued or running jobs" % e["job_type"])
        elif limit not in (0, "max") and e.get("in_progress", 0) > limit:
            odd.append("%s runs %d at once, its limit is %d" % (e["job_type"], e["in_progress"], limit))
    fig.update({"listed": len(entries), "unknown": unknown, "over_target": over, "flag_differs": flag_diff,
                "waiting_total": sum(waiting.values()), "waiting_max": max(waiting.values(), default=0),
                "in_progress_total": sum(e.get("in_progress", 0) for e in entries)})
    out = []
    out.append(["unknown_job_types", "WARN" if unknown else "OK",
                ("not in the reference: " + ", ".join(unknown)) if unknown else "every listed type is in the reference"])
    out.append(["over_target", "WARN" if over else "OK",
                ("above its latency target: " + ", ".join(over)) if over else "no listed type is above its latency target"])
    out.append(["flag_matches", "WARN" if flag_diff else "OK",
                ("the node's over_target flag differs from the reference's targets for: " + ", ".join(flag_diff))
                if flag_diff else "the node's over_target flags agree with the reference's targets"])
    worst = fig["waiting_max"]
    grade = "HIGH" if worst >= lim["waiting_high"] else "WARN" if worst >= lim["waiting_warn"] else "OK"
    out.append(["waiting", grade, "%d jobs waiting in all, at most %d of one type (WARN from %d, HIGH from %d)"
                % (fig["waiting_total"], worst, lim["waiting_warn"], lim["waiting_high"])])
    out.append(["limits", "WARN" if odd else "OK", "; ".join(odd) if odd else "running jobs are within the documented limits"])
    return out


def fee_ladder_steps(fee, data):
    """How many raises take the local fee from normal to at least `fee` (the node's whole-number steps)."""
    cur, steps, top = data["fee"]["normal"], 0, data["fee"]["normal"] * data["fee"]["max_multiple"]
    while cur < fee and cur < top:
        cur = min(cur + cur // data["fee"]["inc_fraction"], top)
        steps += 1
    return steps


def rule_load_factor(info, data, fig):
    factor = number(info.get("load_factor"))
    if factor is None or factor < 1:
        return ["load_factor", "UNKNOWN", "load_factor is missing or not a number of at least 1: %r" % (info.get("load_factor"),)]
    fig["load_factor"] = factor
    if "load_factor_local" in info:
        local = number(info["load_factor_local"])
        if local is None or local <= 1:
            return ["load_factor", "UNKNOWN", "load_factor_local is not a number above 1: %r" % (info["load_factor_local"],)]
        steps = fee_ladder_steps(round(local * data["fee"]["normal"]), data)
        seconds = steps + data["fee"]["raise_after_checks"] - 1
        fig.update({"load_factor_local": local, "local_raise_steps": steps, "local_overloaded_seconds_min": seconds})
        grade = "HIGH" if local >= data["limits"]["local_factor_high"] else "WARN"
        return ["load_factor", grade, "this node raised its own load factor to %s: at least %d raises, so at least %d "
                "one-second checks in a row found a job type over target (HIGH from %s)"
                % (local, steps, seconds, data["limits"]["local_factor_high"])]
    if factor > 1:
        raised = [name for name in OTHER_FACTORS if number(info.get(name)) is not None and info[name] > 1]
        return ["load_factor", "WARN", "load_factor is %s, not raised by this node's own job queue (%s)"
                % (factor, ", ".join(raised) if raised else "no local factor reported")]
    return ["load_factor", "OK", "load_factor is 1 (normal)"]


def rule_io_latency(info, data, fig):
    if "io_latency_ms" not in info:
        return ["io_latency", "N/A", "io_latency_ms not in the reply"]
    value = count(info["io_latency_ms"])
    if value is None:
        return ["io_latency", "UNKNOWN", "io_latency_ms is not a non-negative whole number: %r" % (info["io_latency_ms"],)]
    fig["io_latency_ms"] = value
    limit = data["limits"]["io_latency_warn_ms"]
    return ["io_latency", "WARN" if value >= limit else "OK", "io_latency_ms %d (the node itself warns from %d)" % (value, limit)]


def rule_tx_overflow(info, fig):
    if "jq_trans_overflow" not in info:
        return ["tx_overflow", "N/A", "jq_trans_overflow not in the reply"]
    raw = info["jq_trans_overflow"]
    if not (isinstance(raw, str) and re.fullmatch(r"\d+", raw)):
        return ["tx_overflow", "UNKNOWN", "jq_trans_overflow is not a string of digits: %r" % (raw,)]
    fig["jq_trans_overflow"] = int(raw)
    if int(raw) > 0:
        return ["tx_overflow", "WARN", "%d times since start a peer's transaction was dropped because too many were queued" % int(raw)]
    return ["tx_overflow", "OK", "no transaction dropped for a full queue since start"]


# ---------------------------------------------------------------- rules on the log

def scan_log(path):
    log = {"lines": 0, "slow_nfo": 0, "slow_wrn": 0, "slow_worst_ms": 0, "slow_worst_job": None, "slow_by_job": {},
           "stall_lines": 0, "stall_max_s": 0, "stall_fatal": 0, "abort_lines": 0, "fee_raise_lines": 0,
           "io_latency_lines": 0, "io_latency_max_ms": 0}
    with open(path, encoding="utf-8", errors="replace") as fh:  # text mode: \r\n line ends are read as \n
        for line in fh:
            log["lines"] += 1
            if "Load" not in line and "io_service" not in line:
                continue
            match = SLOW.match(line)
            if match:
                log["slow_nfo" if match.group(1) == "NFO" else "slow_wrn"] += 1
                total = int(match.group(3)) + int(match.group(4))
                log["slow_by_job"][match.group(2)] = log["slow_by_job"].get(match.group(2), 0) + 1
                if total > log["slow_worst_ms"]:
                    log["slow_worst_ms"], log["slow_worst_job"] = total, match.group(2)
                continue
            match = STALL.match(line)
            if match:
                log["stall_lines"] += 1
                log["stall_max_s"] = max(log["stall_max_s"], int(match.group(2)))
                log["stall_fatal"] += 1 if match.group(1) == "FTL" else 0
            elif ABORT.match(line):
                log["abort_lines"] += 1
            elif RAISE.match(line):
                log["fee_raise_lines"] += 1
            else:
                match = IOLAT.match(line)
                if match:
                    log["io_latency_lines"] += 1
                    log["io_latency_max_ms"] = max(log["io_latency_max_ms"], int(match.group(1)))
    return log


def rules_log(log, data):
    if log is None:
        return [[name, "N/A", "no log given"] for name in ("slow_jobs", "stalls", "fee_raise_lines", "io_latency_lines")]
    out = []
    high = data["limits"]["slow_wrn_lines_high"]
    grade = "HIGH" if log["slow_wrn"] >= high else "WARN" if log["slow_wrn"] > 0 else "OK"
    detail = "%d slow-job lines over 1 s (WRN), %d between 0.5 and 1 s (NFO)" % (log["slow_wrn"], log["slow_nfo"])
    if log["slow_worst_job"] is not None:
        detail += "; slowest: %s, %d ms" % (log["slow_worst_job"], log["slow_worst_ms"])
    out.append(["slow_jobs", grade, detail + " (HIGH from %d WRN lines)" % high])
    if log["stall_lines"] or log["abort_lines"]:
        out.append(["stalls", "HIGH", "%d 'Server stalled' lines, longest %d s, %d at FTL level, %d abort lines"
                    % (log["stall_lines"], log["stall_max_s"], log["stall_fatal"], log["abort_lines"])])
    else:
        out.append(["stalls", "OK", "no 'Server stalled' line"])
    out.append(["fee_raise_lines", "WARN" if log["fee_raise_lines"] else "OK",
                "%d 'Raising local fee (JQ overload)' lines" % log["fee_raise_lines"]])
    out.append(["io_latency_lines", "WARN" if log["io_latency_lines"] else "OK",
                "%d 'io_service latency' lines, highest %d ms" % (log["io_latency_lines"], log["io_latency_max_ms"])])
    return out


def check(doc, data, log=None):
    info, fig = info_of(doc), {}
    first, entries = rule_reply(info)
    rules = [first]
    if entries is None:
        rules += [[name, "UNKNOWN", "no usable load section"]
                  for name in ("unknown_job_types", "over_target", "flag_matches", "waiting", "limits")]
    else:
        fig["threads"] = info["load"]["threads"]
        rules += rules_jobs(entries, data, fig)
    rules += [rule_load_factor(info, data, fig), rule_io_latency(info, data, fig), rule_tx_overflow(info, fig)]
    rules += rules_log(log, data)
    if log is not None:
        fig["log"] = log
    overall = max((rule[1] for rule in rules), key=lambda grade: ORDER[grade])  # the first rule is never N/A
    return {"overall": overall, "rules": [{"rule": r[0], "grade": r[1], "detail": r[2]} for r in rules], "figures": fig}


def report(result):
    lines = ["%-18s %-8s %s" % (r["rule"], r["grade"], r["detail"]) for r in result["rules"]]
    return "\n".join(lines + ["OVERALL: %s" % result["overall"]]) + "\n"


# ---------------------------------------------------------------- the node's counters, replayed

def model(rate, latency, seconds, stop_after=None):
    """Replay LoadMonitor's whole-number arithmetic: `rate` jobs of `latency` ms are added in each
    second (only in the first `stop_after` seconds when given); the figures are read at the end
    of each second, as server_info would show them."""
    counts = events = avg_sum = peak_sum = 0
    rows = []
    for second in range(seconds):
        counts -= (counts + 3) // 4  # one decay step per second (it changes nothing while all are 0)
        events -= (events + 3) // 4
        avg_sum -= avg_sum // 4
        peak_sum -= peak_sum // 4
        if stop_after is None or second < stop_after:
            for _ in range(rate):
                counts += 1
                events += 1
                avg_sum += latency
                peak_sum += latency
                peak_sum = max(peak_sum, events * latency * 4)
        rows.append({"second": second, "per_second": counts // 4,
                     "avg_time": avg_sum // (events * 4) if events else 0,
                     "peak_time": peak_sum // (events * 4) if events else 0})
    return rows


def model_table(rate, latency, seconds, stop_after=None):
    rows = model(rate, latency, seconds, stop_after)
    out = ["| second | per_second | avg_time | peak_time |", "| --- | --- | --- | --- |"]
    out += ["| %d | %d | %d | %d |" % (r["second"], r["per_second"], r["avg_time"], r["peak_time"]) for r in rows]
    return "\n".join(out)


# ---------------------------------------------------------------- citations

JOB_LINE = re.compile(r'\s*add\((jt\w+),\s*"(\w+)",\s*(\w+),\s*(\d+)ms,\s*(\d+)ms\);')


def read_source(path, source_dir, commit, repo):
    if source_dir is not None:
        with open(os.path.join(source_dir, path), encoding="utf-8") as fh:
            return fh.read().split("\n")
    import urllib.request
    url = "https://raw.githubusercontent.com/%s/%s/%s" % (repo, commit, path)
    with urllib.request.urlopen(url, timeout=30) as resp:
        return resp.read().decode("utf-8").split("\n")


def check_refs(data, source_dir=None):
    """Return (number of comparisons, list of differences)."""
    files, problems, checked = {}, [], 0

    def lines_of(path):
        if path not in files:
            files[path] = read_source(path, source_dir, data["source"]["commit"], data["source"]["repo"])
        return files[path]

    for key, ref in data["refs"].items():
        checked += 1
        text = lines_of(ref["file"])
        got = text[ref["line"] - 1].strip() if 0 < ref["line"] <= len(text) else "(no such line)"
        if got != ref["expect"]:
            problems.append("%s: %s line %d is %r, expected %r" % (key, ref["file"], ref["line"], got, ref["expect"]))
    text = lines_of(data["job_types_file"])
    in_source = {}
    for number_, line in enumerate(text, 1):
        match = JOB_LINE.match(line)
        if match:
            limit = "max" if match.group(3) == "maxLimit" else int(match.group(3))
            in_source[match.group(2)] = {"enum": match.group(1), "limit": limit, "avg_ms": int(match.group(4)),
                                         "peak_ms": int(match.group(5)), "line": number_}
    for job in data["job_types"]:
        checked += 1
        want = {k: job[k] for k in ("enum", "limit", "avg_ms", "peak_ms", "line")}
        if in_source.get(job["name"]) != want:
            problems.append("job type %s: source has %r, reference has %r" % (job["name"], in_source.get(job["name"]), want))
    checked += 1
    extra = sorted(set(in_source) - {job["name"] for job in data["job_types"]})
    if extra:
        problems.append("job types in the source but not in the reference: " + ", ".join(extra))
    return checked, problems


# ---------------------------------------------------------------- the reference document

def reference(data):
    src, refs = data["source"], data["refs"]

    def cite(*keys):
        parts = []
        for key in keys:
            ref = refs[key]
            parts.append("[%s:%d](https://github.com/%s/blob/%s/%s#L%d)" % (
                ref["file"].split("/")[-1], ref["line"], src["repo"], src["commit"], ref["file"], ref["line"]))
        return "(" + ", ".join(parts) + ")"

    lim, fee = data["limits"], data["fee"]
    ladder, cur = [], fee["normal"]
    for _ in range(8):
        cur += cur // fee["inc_fraction"]
        ladder.append(cur)
    out = []
    add = out.append
    add("# " + data["title"])
    add("")
    add("Generated by `jqload.py reference` from [`jobs.json`](jobs.json). Do not edit by hand.")
    add("Source: `%s` at tag `%s` (commit `%s`). Every link below points at the exact line; "
        "`jqload.py refs --fetch` compares all of them with the source." % (src["repo"], src["tag"], src["commit"]))
    add("")
    add("## Where the figures come from")
    add("")
    add("The node does most of its work as *jobs* that wait in one queue and are run by a small pool of worker threads. "
        "It also times some operations that never enter the queue. For every kind of job it keeps a few decaying "
        "counters, and the admin `server_info` reply shows them under `load` %s. A reply from a public port has "
        "no `load` section." % cite("f_load"))
    add("")
    add("```")
    add("sudo docker exec postfiatd curl -s localhost:5005 -d '{\"method\":\"server_info\"}' | jq .result.info.load")
    add("```")
    add("")
    add("## Fields of `load`")
    add("")
    add("| Field | Meaning |")
    add("| --- | --- |")
    add("| `threads` | Number of worker threads that run jobs %s. |" % cite("f_threads"))
    add("| `job_types[]` | One entry per job type that has something to show: a count, a waiting or running job, or "
        "a peak time %s. A quiet type is left out, so a short list is normal. The `generic` type is never listed %s. |"
        % (cite("listed_when"), cite("skip_generic")))
    add("| `job_type` | The name from the table below. |")
    add("| `per_second` | A smoothed rate, not an exact count: the counter loses a quarter (rounded up) each second "
        "and the reply shows a quarter of it %s. Left out when 0. It reads low: see the worked examples. |"
        % cite("decay_count", "stat_count", "f_per_second"))
    add("| `avg_time` | Smoothed latency in ms (waiting time plus running time of a job; under 2 ms counts as 0 %s). "
        "Not a plain average: see the worked examples %s. Left out when 0. |" % (cite("jitter"), cite("stat_avg", "f_avg_time")))
    add("| `peak_time` | Smoothed peak latency in ms. A new sample lifts it to at least that sample's latency %s, "
        "then it decays. Left out when 0. |" % cite("peak_floor", "stat_peak", "f_peak_time"))
    add("| `waiting` | Jobs of this type in the queue, not yet started %s. Left out when 0. |" % cite("f_waiting"))
    add("| `in_progress` | Jobs of this type running now %s. An admin `server_info` call is itself a `clientRPC` job, "
        "so `clientRPC` with `in_progress: 1` is the call you just made. |" % cite("f_in_progress"))
    add("| `over_target` | `true` when the type is above a latency target %s; left out otherwise. |" % cite("f_over_target"))
    add("")
    add("**Over target** means: the type has a peak target and `peak_time` is above it, or it has an average target "
        "and `avg_time` is above it. A target of 0 means no target; equal to the target is not over %s." % cite("over_rule_peak", "over_rule_avg"))
    add("")
    add("If nothing touched a counter for more than 8 seconds, it is reset to zero instead of decayed %s." % cite("decay_reset"))
    add("")
    add("## Job types")
    add("")
    add("Limit: how many jobs of the type may run at once (`max` = no limit of its own). A type at its limit keeps "
        "further jobs waiting %s. Limit 0 marks a *timing-only* type %s: nothing of that type is queued, the node "
        "only times an operation, so it can show `per_second`, `avg_time` and `peak_time` but not `waiting` or "
        "`in_progress`. Targets of 0 mean the type can never be over target." % (cite("limit_defer", "run_below_limit"), cite("special_job")))
    add("")
    add("| Name in `job_types` | Limit | Avg target (ms) | Peak target (ms) | What it is | Source line |")
    add("| --- | --- | --- | --- | --- | --- |")
    for job in data["job_types"]:
        add("| `%s` | %s | %d | %d | %s | [%d](https://github.com/%s/blob/%s/%s#L%d) |" % (
            job["name"], job["limit"], job["avg_ms"], job["peak_ms"], job["what"], job["line"],
            src["repo"], src["commit"], data["job_types_file"], job["line"]))
    add("")
    with_target = [j for j in data["job_types"] if j["avg_ms"] or j["peak_ms"]]
    add("%d job types in all; %d have a latency target, %d are timing-only. The limits and targets are from the "
        "source lines linked in the table. The \"What it is\" column is a plain description written for this "
        "reference from the job's name and use; it is not a quotation."
        % (len(data["job_types"]), len(with_target), sum(1 for j in data["job_types"] if j["limit"] == 0)))
    add("")
    add("## Worked examples of the counters")
    add("")
    add("These tables are computed by `jqload.py model`, which repeats the node's whole-number arithmetic "
        "%s. They are a reading of the source, not a measurement of a live node." % cite("decay_count", "decay_events", "decay_avg", "decay_peak", "peak_floor"))
    add("")
    add("Ten jobs per second, each taking 400 ms (`jqload.py model --rate 10 --latency 400 --seconds 12`):")
    add("")
    add(model_table(10, 400, 12))
    add("")
    add("`per_second` settles at 9, not 10, and `avg_time` at about a quarter of the real 400 ms, while `peak_time` "
        "shows the real figure. One job per second taking 1000 ms (`--rate 1 --latency 1000 --seconds 12`):")
    add("")
    add(model_table(1, 1000, 12))
    add("")
    add("Here `per_second` shows nothing at all (0 is left out of the reply) and `avg_time` climbs towards the real "
        "1000 ms. So `avg_time` depends on how many jobs arrive as well as on how slow they are: compare it only "
        "with the type's own target, and read `peak_time` for how slow a job really was. One slow job on its own "
        "(`--rate 1 --latency 1000 --seconds 3 --stop-after 1`) is gone from the figures one second later:")
    add("")
    add(model_table(1, 1000, 3, 1))
    add("")
    add("## Slow-job lines in the log")
    add("")
    add("When one job's waiting plus running time is above 500 ms the node writes a line %s, at `NFO` level up to "
        "1 s and at `WRN` level above %s, under the log name `LoadMonitor` %s:" % (cite("slow_log", "slow_text"), cite("slow_warn"), cite("monitor_journal")))
    add("")
    add("```")
    add("2026-Dec-20 10:21:08.975673583 UTC LoadMonitor:NFO Job: sweep run: 833ms wait: 0ms")
    add("```")
    add("")
    add("`run` is how long the job ran and `wait` how long it sat in the queue. A long `wait` with a short `run` "
        "means the worker threads were busy with something else; a long `run` means this job itself was slow "
        "(disk, a lock, or the CPU). The name after `Job:` is the name of the individual job (for example "
        "`NetOPs.heartbeat`), which is not always the type name from the table.")
    add("")
    add("## When the node raises its own load factor")
    add("")
    add("Once a second the node asks whether any job type is over target %s. If so it logs `Raising local fee "
        "(JQ overload): ...` with the whole `load` object %s. The first such check in a row only counts %s; from "
        "the second on, each check raises the local fee level by a quarter %s. The normal level is %d %s, so the "
        "ladder is %s, ... which `server_info` shows as `load_factor_local` %s (the level divided by %d). When no "
        "type is over target, each check lowers the level by a quarter until it is back at %d %s. "
        "`load_factor_local`, `load_factor_net` and `load_factor_cluster` appear only on the admin port and only "
        "when they are not 1 %s."
        % (cite("is_overloaded"), cite("fee_raise_log"), cite("fee_raise_twice"), cite("fee_raise_step", "fee_inc_fraction"),
           fee["normal"], cite("fee_normal"), ", ".join(str(v) for v in ladder),
           ", ".join("%g" % (v / fee["normal"]) for v in ladder[:4]), fee["normal"], fee["normal"],
           cite("fee_lower_step", "fee_dec_fraction"), cite("f_load_factor_local", "f_load_factor_net", "f_load_factor_cluster")))
    add("")
    add("`load_factor` itself %s is the larger of the server's factor and the open-ledger fee escalation, so it "
        "can be above 1 on a healthy node when the network is busy. A raised `load_factor_local` is the one that "
        "says *this node* could not keep up." % cite("f_load_factor"))
    add("")
    add("## \"Server stalled\" lines")
    add("")
    add("The stall detector is switched on when the node has started %s. The main timer job `NetOPs.heartbeat` "
        "%s resets it each time it runs %s. If that has not happened for 10 seconds or more, the node writes "
        "`Server stalled for N seconds.` every 10 seconds %s under the log name `LoadManager` %s: at `WRN` level "
        "below 90 seconds %s and at `FTL` level from 90 seconds %s, with the `load` object beside it. At 600 "
        "seconds it stops itself with `LogicError: Fatal server stall detected` %s. Any of these lines means the "
        "worker threads were blocked: treat it as an incident and look at what the host was doing at that time."
        % (cite("stall_armed"), cite("heartbeat_job"), cite("stall_heartbeat"), cite("stall_interval", "stall_text"),
           cite("manager_journal"), cite("stall_fatal_after"), cite("stall_text_fatal"), cite("stall_abort_after", "stall_abort")))
    add("")
    add("## Two related figures")
    add("")
    add("| Field | Meaning |")
    add("| --- | --- |")
    add("| `io_latency_ms` | How late the node's network event loop ran its last probe %s. From 500 ms the node "
        "logs `io_service latency = N` at `WRN` level %s. |" % (cite("f_io_latency"), cite("io_warn", "io_text")))
    add("| `jq_trans_overflow` | Count since start (sent as a string) of transactions from peers that were dropped "
        "because more than %d transaction jobs were already waiting %s. |" % (250, cite("f_jq_overflow", "overflow_when", "overflow_limit")))
    add("")
    add("## What the checker grades")
    add("")
    add("`jqload.py check FILE [--log LOG]` prints one line per rule. The node's own rules are used where it has "
        "them; the other thresholds are this tool's choices and are marked so.")
    add("")
    add("| Rule | OK | WARN | HIGH | Threshold from |")
    add("| --- | --- | --- | --- | --- |")
    add("| `reply` | `load.job_types` and `load.threads` are present and well formed | | | (UNKNOWN otherwise, exit 3) |")
    add("| `unknown_job_types` | every listed type is in the table above | a listed type is not in the table | | this reference |")
    add("| `over_target` | no listed type above its target | a type is above its target (recomputed from `avg_time` and `peak_time`) | | node |")
    add("| `flag_matches` | the node's `over_target` flags agree with the recomputation | they differ: the node's targets are not the ones in this reference | | this reference |")
    add("| `waiting` | fewer than %d jobs of any one type waiting | %d or more | %d or more | this tool |" % (lim["waiting_warn"], lim["waiting_warn"], lim["waiting_high"]))
    add("| `limits` | running jobs within the documented limits | a type runs more jobs than its limit, or a timing-only type reports queued or running jobs | | this reference |")
    add("| `load_factor` | `load_factor` is 1 | above 1 (the detail says whether this node raised it) | `load_factor_local` is %s or more | this tool |" % lim["local_factor_high"])
    add("| `io_latency` | below %d ms | %d ms or more | | node |" % (lim["io_latency_warn_ms"], lim["io_latency_warn_ms"]))
    add("| `tx_overflow` | `jq_trans_overflow` is 0 | above 0 | | this tool |")
    add("| `slow_jobs` | no slow-job line at `WRN` level | at least one | %d or more | this tool |" % lim["slow_wrn_lines_high"])
    add("| `stalls` | no stall line | | any `Server stalled` or fatal stall line | this tool |")
    add("| `fee_raise_lines` | no `Raising local fee` line | at least one | | this tool |")
    add("| `io_latency_lines` | no `io_service latency` line | at least one | | this tool |")
    add("")
    add("The four log rules read `N/A` without `--log`. `Raising local fee` lines are written at `NFO` level and the "
        "fee changes themselves at debug level, so a log at a higher level shows fewer of them.")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- command line

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("reference")
    p = sub.add_parser("extract")
    p.add_argument("file")
    p = sub.add_parser("check")
    p.add_argument("file")
    p.add_argument("--log")
    p.add_argument("--json")
    p.add_argument("--data")
    p = sub.add_parser("model")
    p.add_argument("--rate", type=int, required=True)
    p.add_argument("--latency", type=int, required=True)
    p.add_argument("--seconds", type=int, default=12)
    p.add_argument("--stop-after", type=int)
    p = sub.add_parser("refs")
    p.add_argument("dir", nargs="?")
    p.add_argument("--fetch", action="store_true")
    p.add_argument("--data")
    args = parser.parse_args(argv)
    if args.cmd == "reference":
        sys.stdout.write(reference(load_data()))
        return 0
    if args.cmd == "model":
        print(model_table(args.rate, args.latency, args.seconds, args.stop_after))
        return 0
    if args.cmd == "refs":
        if bool(args.dir) == bool(args.fetch):
            parser.error("give a folder with the source files or --fetch")
        checked, problems = check_refs(load_data(args.data), args.dir)
        for line in problems:
            print("DIFFERENT: " + line)
        print("citations: %d compared, %d different" % (checked, len(problems)))
        return 1 if problems else 0
    try:
        with open(args.file, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as err:
        print("cannot read %s: %s" % (args.file, err), file=sys.stderr)
        return 4
    if args.cmd == "extract":
        info = info_of(doc)
        json.dump({"info": {key: info[key] for key in KEEP if key in info}}, sys.stdout, indent=1, sort_keys=True)
        sys.stdout.write("\n")
        return 0
    log = None
    if args.log:
        try:
            log = scan_log(args.log)
        except OSError as err:
            print("cannot read %s: %s" % (args.log, err), file=sys.stderr)
            return 4
    result = check(doc, load_data(args.data), log)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=1, sort_keys=True)
            fh.write("\n")
    sys.stdout.write(report(result))
    return EXIT[result["overall"]]


if __name__ == "__main__":
    sys.exit(main())
