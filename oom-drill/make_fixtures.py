#!/usr/bin/env python3
"""Writes fixtures/clean/ (a synthetic healthy 4 GB host) and fixtures/cases.json.

Every case lists the expected status of all 9 checks and all 5 injects, written out in
full. Expectations are set by hand here from the documented rules, not by running the tool.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
FX = os.path.join(HERE, "fixtures")


def meminfo(avail=1600000, swap_total=2000000, swap_free=1900000):
    return ("MemTotal:        4000000 kB\nMemFree:          500000 kB\nMemAvailable:    %d kB\n"
            "SwapTotal:       %d kB\nSwapFree:        %d kB\n" % (avail, swap_total, swap_free))


def pressure(some=0.50, full=0.20):
    return ("some avg10=0.00 avg60=%.2f avg300=0.10 total=1000\n"
            "full avg10=0.00 avg60=%.2f avg300=0.05 total=500\n" % (some, full))


def vmstat(oom=0):
    return "pswpin 10\npswpout 20\npgmajfault 30\noom_kill %d\n" % oom


def dstate(status="running", started="2026-12-01T00:00:00.000000000Z", restarts=0, oomkilled="false"):
    return "%s|%s|%d|%s|1234\n" % (status, started, restarts, oomkilled)


def events(oom_kill=0):
    return "low 0\nhigh 0\nmax 0\noom 0\noom_kill %d\noom_group_kill 0\n" % oom_kill


def pstatus(rss=2000000):
    return "Name:\tpostfiatd\nVmRSS:\t %d kB\nVmSwap:\t       0 kB\n" % rss


def sstate(state="proposing"):
    return json.dumps({"server_state": state, "validated_age": 3, "peers": 21}) + "\n"


CLEAN = {
    "meminfo": meminfo(),                      # 40.00% available, swap 5.00% used
    "pressure_memory": pressure(),
    "vmstat": vmstat(),
    "docker_state.txt": dstate(),
    "cgroup_memory_events": events(),
    "proc_status": pstatus(),                  # RSS 50.00% of RAM
    "server_state.json": sstate(),
    # collected 2026-12-10T00:00:00Z = 9 days after StartedAt
    "meta.json": json.dumps({"tool_version": "fixture", "collected_epoch": 1796860800,
                             "collected_utc": "2026-12-10T00:00:00Z", "container": "postfiatd", "errors": []}) + "\n",
}

CASES = []


def case(name, rc, checks=None, injects=None, set=None, delete=None, args=None):
    exp_c = {"C%02d" % i: "PASS" for i in range(1, 10)}
    exp_i = {"I%d" % i: "NOT_FIRED" for i in range(1, 6)}
    exp_c.update(checks or {})
    exp_i.update(injects or {})
    c = {"name": name, "expect": {"rc": rc, "checks": exp_c, "injects": exp_i}}
    if set:
        c["set"] = set
    if delete:
        c["delete"] = delete
    if args:
        c["args"] = args
    CASES.append(c)


case("clean", 0)
# --- memory available (C01, inject I1) ---
case("mem_available_12pct_warn", 1, {"C01": "WARN"}, {"I1": "FIRED"}, set={"meminfo": meminfo(avail=480000)})
case("mem_available_3pct_fail", 2, {"C01": "FAIL"}, {"I1": "FIRED"}, set={"meminfo": meminfo(avail=120000)})
case("mem_available_exactly_15pct_pass", 0, set={"meminfo": meminfo(avail=600000)})
case("mem_warn_flag_50_makes_40pct_warn", 1, {"C01": "WARN"}, {"I1": "FIRED"}, args=["--mem-warn-pct", "50"])
# --- swap (C02, inject I2) ---
case("swap_60pct_used_warn", 1, {"C02": "WARN"}, {"I2": "FIRED"}, set={"meminfo": meminfo(swap_free=800000)})
case("swap_95pct_used_fail", 2, {"C02": "FAIL"}, {"I2": "FIRED"}, set={"meminfo": meminfo(swap_free=100000)})
case("swap_total_zero_warn", 1, {"C02": "WARN"}, {"I2": "FIRED"}, set={"meminfo": meminfo(swap_total=0, swap_free=0)})
# --- pressure (C03/C04, inject I3) ---
case("psi_some_12_warn", 1, {"C03": "WARN"}, {"I3": "FIRED"}, set={"pressure_memory": pressure(some=12.0)})
case("psi_some_45_full_25_fail", 2, {"C03": "FAIL", "C04": "FAIL"}, {"I3": "FIRED"},
     set={"pressure_memory": pressure(some=45.0, full=25.0)})
case("psi_file_has_only_some_line", 3, {"C04": "UNKNOWN"}, {"I3": "UNKNOWN"},
     set={"pressure_memory": "some avg10=0.00 avg60=0.50 avg300=0.10 total=1000\n"})
# --- OOM kills (C05/C06, inject I4) ---
case("kernel_oom_kill_1_fail", 2, {"C05": "FAIL"}, {"I4": "FIRED"}, set={"vmstat": vmstat(oom=1)})
case("cgroup_oom_kill_2_fail", 2, {"C06": "FAIL"}, {"I4": "FIRED"}, set={"cgroup_memory_events": events(oom_kill=2)})
case("docker_oomkilled_true_fail", 2, {"C06": "FAIL"}, {"I4": "FIRED"}, set={"docker_state.txt": dstate(oomkilled="true")})
# --- container RSS (C07, context only, no inject) ---
case("rss_75pct_warn", 1, {"C07": "WARN"}, set={"proc_status": pstatus(rss=3000000)})
case("rss_92pct_fail", 2, {"C07": "FAIL"}, set={"proc_status": pstatus(rss=3700000)})
# --- restart / catching up (C08/C09, inject I5) ---
case("restart_count_1_warn", 1, {"C08": "WARN"}, {"I5": "FIRED"}, set={"docker_state.txt": dstate(restarts=1)})
case("started_20_min_before_collection_warn", 1, {"C08": "WARN"}, {"I5": "FIRED"},
     set={"docker_state.txt": dstate(started="2026-12-09T23:40:00.000000000Z")})
case("docker_status_exited_fail", 2, {"C08": "FAIL"}, {"I5": "FIRED"}, set={"docker_state.txt": dstate(status="exited")})
case("server_state_syncing_warn", 1, {"C09": "WARN"}, {"I5": "FIRED"}, set={"server_state.json": sstate("syncing")})
case("server_state_disconnected_fail", 2, {"C09": "FAIL"}, {"I5": "FIRED"}, set={"server_state.json": sstate("disconnected")})
# --- missing or unreadable input must give UNKNOWN, never PASS ---
case("missing_meminfo", 3, {"C01": "UNKNOWN", "C02": "UNKNOWN", "C07": "UNKNOWN"},
     {"I1": "UNKNOWN", "I2": "UNKNOWN"}, delete=["meminfo"])
case("meminfo_is_garbage_text", 3, {"C01": "UNKNOWN", "C02": "UNKNOWN", "C07": "UNKNOWN"},
     {"I1": "UNKNOWN", "I2": "UNKNOWN"}, set={"meminfo": "not a meminfo file\n"})
case("missing_pressure_memory", 3, {"C03": "UNKNOWN", "C04": "UNKNOWN"}, {"I3": "UNKNOWN"}, delete=["pressure_memory"])
case("missing_vmstat", 3, {"C05": "UNKNOWN"}, {"I4": "UNKNOWN"}, delete=["vmstat"])
case("vmstat_without_oom_kill_line", 3, {"C05": "UNKNOWN"}, {"I4": "UNKNOWN"},
     set={"vmstat": "pswpin 10\npswpout 20\npgmajfault 30\n"})
case("missing_cgroup_memory_events", 3, {"C06": "UNKNOWN"}, {"I4": "UNKNOWN"}, delete=["cgroup_memory_events"])
case("missing_docker_state", 3, {"C06": "UNKNOWN", "C08": "UNKNOWN"}, {"I4": "UNKNOWN", "I5": "UNKNOWN"},
     delete=["docker_state.txt"])
case("missing_proc_status", 3, {"C07": "UNKNOWN"}, delete=["proc_status"])
case("missing_server_state", 3, {"C09": "UNKNOWN"}, {"I5": "UNKNOWN"}, delete=["server_state.json"])
case("missing_meta_json", 3, {"C08": "UNKNOWN"}, {"I5": "UNKNOWN"}, delete=["meta.json"])
# --- combinations ---
case("missing_docker_state_and_cgroup_oom_kill_3", 2, {"C06": "FAIL", "C08": "UNKNOWN"},
     {"I4": "FIRED", "I5": "UNKNOWN"}, set={"cgroup_memory_events": events(oom_kill=3)}, delete=["docker_state.txt"])
case("docker_oomkilled_true_and_missing_cgroup_memory_events", 2, {"C06": "FAIL"}, {"I4": "FIRED"},
     set={"docker_state.txt": dstate(oomkilled="true")}, delete=["cgroup_memory_events"])
case("kernel_oom_kill_1_and_missing_pressure_memory", 2, {"C05": "FAIL", "C03": "UNKNOWN", "C04": "UNKNOWN"},
     {"I4": "FIRED", "I3": "UNKNOWN"}, set={"vmstat": vmstat(oom=1)}, delete=["pressure_memory"])
case("mem_available_12pct_and_missing_server_state", 3, {"C01": "WARN", "C09": "UNKNOWN"},
     {"I1": "FIRED", "I5": "UNKNOWN"}, set={"meminfo": meminfo(avail=480000)}, delete=["server_state.json"])

if __name__ == "__main__":
    os.makedirs(os.path.join(FX, "clean"), exist_ok=True)
    for name, text in CLEAN.items():
        with open(os.path.join(FX, "clean", name), "w") as f:
            f.write(text)
    with open(os.path.join(FX, "cases.json"), "w") as f:
        json.dump(CASES, f, indent=1)
        f.write("\n")
    print("wrote %d clean files and %d cases" % (len(CLEAN), len(CASES)))
