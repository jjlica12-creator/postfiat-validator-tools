#!/usr/bin/env python3
"""make_fixtures.py - write the base snapshots under fixtures/base/. Round, invented numbers.

The expectations for each case are written by hand in fixtures/cases.json, not produced here.
"""
import copy
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
T = 1800000000  # 2027-01-15 08:00:00 UTC
CLOSE = T - 946684800 - 2  # newest validated ledger closed 2 s before the snapshot


def ledgers(n, flagged=0):
    return [{"seq": 9000100 - i, "close_time": CLOSE - 3 * i, "parent_close_time": CLOSE - 3 * i - 3,
             "close_flags": 1 if i < flagged else 0, "close_time_resolution": 10} for i in range(n)]


healthy = {
    "schema": "clocksync.snapshot.v1", "collected_epoch": float(T), "collected_at": "2027-01-15T08:00:00Z",
    "host": {
        "services": [{"id": "chrony.service", "active": True}],
        "kernel": {"adjtimex_return": 0, "status": 0, "unsync": False, "maxerror_us": 8000, "esterror_us": 3, "freq_ppm": 5.9, "tai": 37},
        "timedatectl": {"NTP": "yes", "NTPSynchronized": "yes", "LocalRTC": "no", "Timezone": "Etc/UTC"},
        "clocksource": {"current": "tsc", "available": ["tsc", "kvm-clock", "hpet", "acpi_pm"]},
        "chrony": {"available": True,
                   "tracking": {"stratum": 4, "ref_time_epoch": T - 10.0, "system_offset_s": 0.000002, "last_offset_s": 0.000001,
                                "rms_offset_s": 0.000003, "freq_ppm": -5.9, "skew_ppm": 0.05, "root_delay_s": 0.0004,
                                "root_dispersion_s": 0.0003, "update_interval_s": 16.0, "leap_status": "Normal"},
                   "sources": [{"mode": "^", "state": "*", "stratum": 3, "poll": 4, "reach": 255, "last_rx_s": 9, "offset_s": 0.000002, "error_s": 0.0005},
                               {"mode": "^", "state": "-", "stratum": 2, "poll": 8, "reach": 255, "last_rx_s": 100, "offset_s": -0.003, "error_s": 0.011},
                               {"mode": "^", "state": "-", "stratum": 2, "poll": 8, "reach": 255, "last_rx_s": 30, "offset_s": 0.0001, "error_s": 0.002},
                               {"mode": "^", "state": "?", "stratum": 2, "poll": 6, "reach": 0, "last_rx_s": 900000, "offset_s": 0.0002, "error_s": 0.008}]}},
    "node": {"available": True, "rpc_sent_epoch": T + 0.10, "rpc_received_epoch": T + 0.14, "newest_read_epoch": T + 0.2,
             "server_info": {"time": "2027-Jan-15 08:00:00.120000 UTC", "build_version": "1.0.9", "server_state": "proposing",
                             "validated_seq": 9000100, "validated_age": 2},
             "ledgers": ledgers(20)},
}

host_only = copy.deepcopy(healthy)
host_only["host"]["chrony"] = {"available": False, "reason": "chronyc is not installed"}
host_only["host"]["services"] = [{"id": "systemd-timesyncd.service", "active": True}]
host_only["node"] = {"available": False, "reason": "node not asked (no --live-exec)"}

bases = {"healthy": healthy, "host_only": host_only}
for n, k in ((100, 9), (100, 10), (100, 49), (100, 50), (9, 0)):
    b = copy.deepcopy(healthy)
    b["node"]["ledgers"] = ledgers(n, k)
    bases[f"ledgers_{n}_flagged_{k}"] = b

os.makedirs(os.path.join(HERE, "fixtures", "base"), exist_ok=True)
for name, snap in bases.items():
    with open(os.path.join(HERE, "fixtures", "base", name + ".json"), "w") as f:
        json.dump(snap, f, indent=1, sort_keys=True)
        f.write("\n")
print(f"{len(bases)} base snapshots written")
