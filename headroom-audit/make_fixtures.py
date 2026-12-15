#!/usr/bin/env python3
"""Write the synthetic fixture snapshot (fixtures/clean) and fixtures/cases.json.
All values are invented; nothing here comes from a real host."""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CLEAN = os.path.join(HERE, "fixtures", "clean")

LIMITS = """Limit                     Soft Limit           Hard Limit           Units
Max cpu time              unlimited            unlimited            seconds
Max processes             unlimited            unlimited            processes
Max open files            %s                 524288               files
Max locked memory         8388608              8388608              bytes
"""
STATUS = """Name:\tvalidatord
VmRSS:\t %d kB
VmSwap:\t %d kB
Threads:\t%d
"""
MEMINFO = """MemTotal:        8000000 kB
MemFree:          500000 kB
MemAvailable:    %d kB
SwapTotal:       %d kB
SwapFree:        %d kB
"""

clean = {
    "now.txt": "1800000000\n",
    "pid.txt": "4242\n",
    "container.txt": "pid=4242 started=2026-01-01T00:00:00Z restarts=0 status=running\n",
    "proc-limits.txt": LIMITS % "1024",
    "proc-status.txt": STATUS % (2000000, 0, 24),
    "proc-cgroup.txt": "0::/system.slice/docker-fixture.scope\n",
    "fd-count.txt": "100\n",
    "maps-count.txt": "300\n",
    "oom_score.txt": "830\n",
    "oom_score_adj.txt": "0\n",
    "meminfo.txt": MEMINFO % (4000000, 2000000, 2000000),
    "file-nr.txt": "2000\t0\t1000000\n",
    "max_map_count.txt": "65530\n",
    "threads-max.txt": "60000\n",
    "somaxconn.txt": "4096\n",
    "conntrack_count.txt": "100\n",
    "conntrack_max.txt": "262144\n",
    "thp-enabled.txt": "always [madvise] never\n",
    "cgroup-memory.max.txt": "max\n",
    "cgroup-memory.current.txt": "2100000000\n",
    "cgroup-memory.events.txt": "low 0\nhigh 0\nmax 0\noom 0\noom_kill 0\noom_group_kill 0\n",
    "cgroup-pids.max.txt": "max\n",
    "cgroup-pids.current.txt": "30\n",
}

# Every case starts from the clean snapshot. "expect" lists every check that must NOT be
# PASS; "target" is the check the case is about (its expected status is stated even when
# it is PASS); "values" are exact numbers the audit must report.
cases = [
    {"name": "clean", "target": "C01_open_files", "expect": {"C01_open_files": "PASS"}, "exit": 0,
     "values": {"C01_open_files": {"used": 100, "limit": 1024, "headroom": 924, "used_pct": 9.77}}},
    {"name": "fd_69pct_pass", "set": {"fd-count.txt": "716\n"}, "target": "C01_open_files",
     "expect": {"C01_open_files": "PASS"}, "exit": 0,
     "values": {"C01_open_files": {"used_pct": 69.92}}},
    {"name": "fd_70pct_warn", "set": {"fd-count.txt": "717\n"}, "target": "C01_open_files",
     "expect": {"C01_open_files": "WARN"}, "exit": 1,
     "values": {"C01_open_files": {"used_pct": 70.02, "headroom": 307}}},
    {"name": "fd_90pct_fail", "set": {"fd-count.txt": "922\n"}, "target": "C01_open_files",
     "expect": {"C01_open_files": "FAIL"}, "exit": 2,
     "values": {"C01_open_files": {"used_pct": 90.04, "headroom": 102}}},
    {"name": "fd_soft_unlimited", "set": {"proc-limits.txt": LIMITS % "unlimited"},
     "target": "C01_open_files", "expect": {"C01_open_files": "PASS"}, "exit": 0},
    {"name": "fd_count_missing", "remove": ["fd-count.txt"], "target": "C01_open_files",
     "expect": {"C01_open_files": "UNKNOWN"}, "exit": 1},
    {"name": "pids_limit_fail", "set": {"cgroup-pids.max.txt": "32\n"}, "target": "C02_cgroup_pids",
     "expect": {"C02_cgroup_pids": "FAIL"}, "exit": 2,
     "values": {"C02_cgroup_pids": {"used": 30, "limit": 32, "headroom": 2}}},
    {"name": "threads_warn", "set": {"threads-max.txt": "32\n"}, "target": "C03_threads",
     "expect": {"C03_threads": "WARN"}, "exit": 1,
     "values": {"C03_threads": {"used": 24, "limit": 32, "used_pct": 75.0}}},
    {"name": "maps_fail", "set": {"maps-count.txt": "60000\n"}, "target": "C04_memory_maps",
     "expect": {"C04_memory_maps": "FAIL"}, "exit": 2,
     "values": {"C04_memory_maps": {"headroom": 5530}}},
    {"name": "mem_available_warn", "set": {"meminfo.txt": MEMINFO % (1000000, 2000000, 2000000)},
     "target": "C05_host_memory", "expect": {"C05_host_memory": "WARN"}, "exit": 1,
     "values": {"C05_host_memory": {"headroom": 1000000}}},
    {"name": "mem_available_fail", "set": {"meminfo.txt": MEMINFO % (300000, 2000000, 2000000)},
     "target": "C05_host_memory", "expect": {"C05_host_memory": "FAIL"}, "exit": 2},
    {"name": "rss_warn", "set": {"proc-status.txt": STATUS % (6000000, 0, 24)},
     "target": "C06_process_rss", "expect": {"C06_process_rss": "WARN"}, "exit": 1,
     "values": {"C06_process_rss": {"used_pct": 75.0}}},
    {"name": "rss_fail", "set": {"proc-status.txt": STATUS % (7400000, 0, 24)},
     "target": "C06_process_rss", "expect": {"C06_process_rss": "FAIL"}, "exit": 2},
    {"name": "no_swap_pass", "set": {"meminfo.txt": MEMINFO % (4000000, 0, 0)},
     "target": "C07_swap", "expect": {"C07_swap": "PASS"}, "exit": 0},
    {"name": "swap_used_fail", "set": {"meminfo.txt": MEMINFO % (4000000, 2000000, 100000)},
     "target": "C07_swap", "expect": {"C07_swap": "FAIL"}, "exit": 2,
     "values": {"C07_swap": {"used_pct": 95.0}}},
    {"name": "process_swapped_warn", "set": {"proc-status.txt": STATUS % (2000000, 5000, 24)},
     "target": "C07_swap", "expect": {"C07_swap": "WARN"}, "exit": 1},
    {"name": "cgroup_memory_warn", "set": {"cgroup-memory.max.txt": "2800000000\n"},
     "target": "C08_cgroup_memory", "expect": {"C08_cgroup_memory": "WARN"}, "exit": 1,
     "values": {"C08_cgroup_memory": {"used_pct": 75.0, "headroom": 700000000}}},
    {"name": "no_cgroup_limit_files", "remove": ["cgroup-memory.max.txt", "cgroup-pids.max.txt"],
     "target": "C08_cgroup_memory",
     "expect": {"C08_cgroup_memory": "NOT_APPLICABLE", "C02_cgroup_pids": "NOT_APPLICABLE",
                "C09_oom": "PASS"}, "exit": 0},
    {"name": "no_cgroup_files_at_all",
     "remove": ["cgroup-memory.max.txt", "cgroup-memory.current.txt", "cgroup-memory.events.txt",
                "cgroup-pids.max.txt", "cgroup-pids.current.txt"],
     "target": "C09_oom",
     "expect": {"C08_cgroup_memory": "NOT_APPLICABLE", "C02_cgroup_pids": "NOT_APPLICABLE",
                "C09_oom": "UNKNOWN"}, "exit": 1, "values": {"C09_oom": {"oom_kills": None}}},
    {"name": "oom_events_missing", "remove": ["cgroup-memory.events.txt"], "target": "C09_oom",
     "expect": {"C09_oom": "UNKNOWN"}, "exit": 1,
     "values": {"C09_oom": {"oom_kills": None, "oom_score_adj": 0}}},
    {"name": "oom_events_no_kill_line", "set": {"cgroup-memory.events.txt": "low 0\nhigh 0\nmax 0\n"},
     "target": "C09_oom", "expect": {"C09_oom": "UNKNOWN"}, "exit": 1},
    {"name": "oom_events_missing_adj_pos", "remove": ["cgroup-memory.events.txt"],
     "set": {"oom_score_adj.txt": "500\n"}, "target": "C09_oom",
     "expect": {"C09_oom": "UNKNOWN"}, "exit": 1},
    {"name": "oom_kill_fail",
     "set": {"cgroup-memory.events.txt": "low 0\nhigh 0\nmax 0\noom 1\noom_kill 2\noom_group_kill 0\n"},
     "target": "C09_oom", "expect": {"C09_oom": "FAIL"}, "exit": 2,
     "values": {"C09_oom": {"oom_kills": 2}}},
    {"name": "oom_adj_positive_warn", "set": {"oom_score_adj.txt": "500\n"}, "target": "C09_oom",
     "expect": {"C09_oom": "WARN"}, "exit": 1, "values": {"C09_oom": {"oom_score_adj": 500}}},
    {"name": "oom_adj_negative_pass", "set": {"oom_score_adj.txt": "-500\n"}, "target": "C09_oom",
     "expect": {"C09_oom": "PASS"}, "exit": 0},
    {"name": "conntrack_fail", "set": {"conntrack_count.txt": "250000\n"}, "target": "C10_conntrack",
     "expect": {"C10_conntrack": "FAIL"}, "exit": 2,
     "values": {"C10_conntrack": {"headroom": 12144}}},
    {"name": "conntrack_not_loaded", "remove": ["conntrack_count.txt", "conntrack_max.txt"],
     "target": "C10_conntrack", "expect": {"C10_conntrack": "NOT_APPLICABLE"}, "exit": 0},
    {"name": "system_files_warn", "set": {"file-nr.txt": "800000\t0\t1000000\n"},
     "target": "C11_system_files", "expect": {"C11_system_files": "WARN"}, "exit": 1,
     "values": {"C11_system_files": {"used_pct": 80.0}}},
    {"name": "somaxconn_low_warn", "set": {"somaxconn.txt": "128\n"}, "target": "C12_listen_backlog",
     "expect": {"C12_listen_backlog": "WARN"}, "exit": 1,
     "values": {"C12_listen_backlog": {"value": 128}}},
    {"name": "thp_always_warn", "set": {"thp-enabled.txt": "[always] madvise never\n"},
     "target": "C13_transparent_hugepage", "expect": {"C13_transparent_hugepage": "WARN"}, "exit": 1,
     "values": {"C13_transparent_hugepage": {"value": "always"}}},
    {"name": "thp_garbage_unknown", "set": {"thp-enabled.txt": "garbage\n"},
     "target": "C13_transparent_hugepage", "expect": {"C13_transparent_hugepage": "UNKNOWN"}, "exit": 1},
    {"name": "limits_garbage_unknown", "set": {"file-nr.txt": "not numbers\n"},
     "target": "C11_system_files", "expect": {"C11_system_files": "UNKNOWN"}, "exit": 1},
]

os.makedirs(CLEAN, exist_ok=True)
for name, content in clean.items():
    with open(os.path.join(CLEAN, name), "w") as f:
        f.write(content)
with open(os.path.join(HERE, "fixtures", "cases.json"), "w") as f:
    json.dump(cases, f, indent=1)
    f.write("\n")
print("wrote %d fixture files and %d cases" % (len(clean), len(cases)))
