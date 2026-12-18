#!/usr/bin/env python3
"""Self-test for incident_timeline.py. Fixtures are generated here (no host needed).

Usage: python3 selftest.py [path/to/incident_timeline.py]
Exit 0 when every check passes, 1 otherwise.
"""
import hashlib
import importlib.util
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "incident_timeline.py")
spec = importlib.util.spec_from_file_location("it", TOOL)
it = importlib.util.module_from_spec(spec)
spec.loader.exec_module(it)

BASE = 1900000000 * 1000000          # fixture epoch, microseconds
B1, B2, B3 = "a" * 32, "b" * 32, "c" * 32
CID = "0123456789ab" + "c" * 52
OTHER = "f" * 64
HOST = "fixture-host"
IP_A = ".".join(str(n) for n in (203, 0, 113, 7))      # documentation-range addresses,
IP_B = ".".join(str(n) for n in (198, 51, 100, 9))     # built here so the repo holds no literals
results = []


def check(name, got, want):
    ok = got == want
    results.append(ok)
    print("%s %s%s" % ("PASS" if ok else "FAIL", name, "" if ok else "  got=%r want=%r" % (got, want)))


class Journal:
    """Builds raw `journalctl -o json` lines. Each boot has its own monotonic clock."""

    def __init__(self):
        self.lines, self.boot_start, self.shift = [], {}, {}

    def boot(self, boot, t):
        self.boot_start[boot] = t
        self.shift[boot] = 0.0

    def step(self, boot, seconds):
        """From now on the wall clock of this boot reads `seconds` more."""
        self.shift[boot] += seconds

    def add(self, t, boot, ident, msg, raw=None):
        """t = true seconds since BASE. Wall time = true time + shift - total later shift."""
        e = {"__REALTIME_TIMESTAMP": str(BASE + int(round((t + self.shift[boot]) * 1e6))),
             "__MONOTONIC_TIMESTAMP": str(int(round((t - self.boot_start[boot]) * 1e6)) + 1000000),
             "_BOOT_ID": boot, "_HOSTNAME": HOST, "SYSLOG_IDENTIFIER": ident, "MESSAGE": msg}
        self.lines.append(json.dumps(e) if raw is None else raw)
        return self


def std_shutdown(j, b, t, request=True, journal_stop=True, container=True):
    if request:
        j.add(t, b, "sudo", "  op : PWD=/home/op ; USER=root ; COMMAND=/usr/bin/systemctl reboot")
        j.add(t + 0.01, b, "systemd-logind", "The system will reboot now!")
    j.add(t + 0.3, b, "systemd", "Stopping docker.service - Docker Application Container Engine...")
    if container:
        j.add(t + 1.5, b, "systemd", "docker-%s.scope: Deactivated successfully." % CID)
    j.add(t + 1.8, b, "systemd", "Stopped docker.service - Docker Application Container Engine.")
    if journal_stop:
        j.add(t + 8.0, b, "systemd-journald", "Journal stopped")


def std_boot(j, b, t, container=True, monitor=True):
    j.boot(b, t)
    j.add(t, b, "kernel", "Linux version 6.8.0-fixture (x86_64)")
    j.add(t + 0.05, b, "systemd-journald", "Journal started")
    j.add(t + 4.5, b, "systemd", "Reached target network-online.target - Network is Online.")
    j.add(t + 6.0, b, "systemd", "Starting docker.service - Docker Application Container Engine...")
    if container:
        j.add(t + 7.5, b, "systemd", "Started docker-%s.scope - libcontainer container %s." % (CID, CID))
    j.add(t + 8.0, b, "systemd", "Started docker.service - Docker Application Container Engine.")
    j.add(t + 9.0, b, "systemd", "Startup finished in 1.000s (kernel) + 8.000s (userspace) = 9.000s.")
    if monitor:
        j.add(t + 60.0, b, "validator-healthcheck", "ok: proposing")


def started_at(true_s):
    us = BASE + int(round(true_s * 1e6))
    return it.iso(us)[:-1] + "000Z"


def snapshot(tmp, name, j, container="default", cid=CID, started=None):
    d = os.path.join(tmp, name)
    os.makedirs(d)
    rules = it.compile_rules(cid, it.DEFAULT_MONITOR)
    events, boots, bad = it.filter_journal(j.lines, rules)
    with open(os.path.join(d, "journal.jsonl"), "w") as f:
        for e in events:
            f.write(json.dumps(e, sort_keys=True) + "\n")
    with open(os.path.join(d, "boots.json"), "w") as f:
        json.dump({"boots": boots, "unparsed_lines": bad}, f)
    if container == "default":
        c = {"available": True, "id": CID[:12], "status": "running", "started_at": started,
             "finished_at": "0001-01-01T00:00:00Z", "restart_count": "0", "oom_killed": "false",
             "exit_code": "0"}
    else:
        c = container
    if c is not None:
        with open(os.path.join(d, "container.json"), "w") as f:
            json.dump(c, f)
    with open(os.path.join(d, "meta.json"), "w") as f:
        json.dump({"since": "fixture", "until": "fixture"}, f)
    return d, events, boots, bad


def built(d):
    return it.build(it.load_snapshot(d))


def val(m):
    return (m["value_s"], m["status"])


def main():
    tmp = tempfile.mkdtemp(prefix="incident-timeline-selftest-")
    try:
        run_cases(tmp)
    finally:
        shutil.rmtree(tmp)
    bad = results.count(False)
    print("selftest: %d checks, %d passed, %d failed" % (len(results), len(results) - bad, bad))
    return 1 if bad else 0


def run_cases(tmp):
    # 1. clean reboot: shutdown at t=600, journal stops 608, kernel boots 612, container up 619.5
    j = Journal()
    j.boot(B1, 0)
    j.add(100, B1, "validator-healthcheck", "ok: proposing")
    std_shutdown(j, B1, 600)
    std_boot(j, B2, 612)
    d, events, boots, bad = snapshot(tmp, "clean", j, started=started_at(619.45))
    r = built(d)
    rb = r["reboots"][0]
    check("clean: classification", r["classification"], "clean_reboot")
    check("clean: reboots counted", r["summary"]["reboots"], 1)
    check("clean: host_down", val(rb["host_down"]), (4.0, "MEASURED"))
    check("clean: container_not_running", val(rb["container_not_running"]), (18.0, "MEASURED"))
    check("clean: shutdown_duration", val(rb["shutdown_duration"]), (8.0, "MEASURED"))
    check("clean: request_to_container_stop", val(rb["request_to_container_stop"]), (1.5, "MEASURED"))
    check("clean: boot_to_network_online", val(rb["boot_to_network_online"]), (4.5, "MEASURED"))
    check("clean: boot_to_container_start", val(rb["boot_to_container_start"]), (7.5, "MEASURED"))
    check("clean: first monitor check gap", val(rb["container_start_to_first_monitor_check"]), (52.5, "MEASURED"))
    check("clean: first monitor text", rb["first_monitor_check_text"], "ok: proposing")
    check("clean: totals", (val(r["summary"]["host_down_total"]), val(r["summary"]["container_not_running_total"])),
          ((4.0, "MEASURED"), (18.0, "MEASURED")))
    check("clean: no clock correction key", "clock_corrected_s" in rb["host_down"], False)
    check("clean: container_now matches", r["container_now"]["matches_last_start_in_window"], "YES")
    check("clean: events kept / entries read", (len(events), boots[0]["entries"] + boots[1]["entries"]), (15, 15))
    check("clean: timeline anchored on the request", [e["t_rel_s"] for e in r["timeline"] if e["kind"] == "shutdown_requested"][0], 0.0)
    check("clean: timeline order", [e["kind"] for e in r["timeline"]][1:8],
          ["shutdown_requested", "shutdown_requested", "docker_stopping", "container_stopped",
           "docker_stopped", "journal_stopped", "kernel_boot"])
    check("clean: no problems", r["problems"], [])
    text = it.render(r)
    check("clean: text names the classification", "classification: clean_reboot" in text, True)
    check("clean: deterministic JSON", hashlib.sha256(json.dumps(built(d), sort_keys=True).encode()).hexdigest(),
          hashlib.sha256(json.dumps(r, sort_keys=True).encode()).hexdigest())

    # 2. crash: old boot's last line at t=590, nothing about shutdown, kernel boots at 650
    j = Journal()
    j.boot(B1, 0)
    j.add(590, B1, "validator-healthcheck", "ok: proposing")
    std_boot(j, B2, 650)
    d, *_ = snapshot(tmp, "crash", j, started=started_at(657.5))
    r = built(d)
    rb = r["reboots"][0]
    check("crash: classification", r["classification"], "crash_reboot")
    check("crash: host_down is an upper bound", val(rb["host_down"]), (60.0, "UPPER_BOUND"))
    check("crash: container_not_running is an upper bound", val(rb["container_not_running"]), (67.5, "UPPER_BOUND"))
    check("crash: shutdown_duration UNKNOWN", val(rb["shutdown_duration"]), (None, "UNKNOWN"))
    check("crash: request_to_container_stop UNKNOWN", val(rb["request_to_container_stop"]), (None, "UNKNOWN"))
    check("crash: total keeps the upper-bound label", val(r["summary"]["host_down_total"]), (60.0, "UPPER_BOUND"))

    # 3. container restart without host reboot
    j = Journal()
    j.boot(B1, 0)
    j.add(100, B1, "sudo", "  op : PWD=/home/op ; USER=root ; COMMAND=/usr/bin/docker restart validator")
    j.add(101.25, B1, "systemd", "docker-%s.scope: Deactivated successfully." % CID)
    j.add(113.75, B1, "systemd", "Started docker-%s.scope - libcontainer container %s." % (CID, CID))
    j.add(160, B1, "validator-healthcheck", "ok: proposing")
    d, *_ = snapshot(tmp, "restart", j, started=started_at(113.7))
    r = built(d)
    check("restart: classification", r["classification"], "container_restart")
    check("restart: no reboot", (r["summary"]["reboots"], r["reboots"]), (0, []))
    check("restart: host_down_total is zero", val(r["summary"]["host_down_total"]), (0.0, "MEASURED"))
    check("restart: container_not_running", val(r["container_restarts"][0]["container_not_running"]), (12.5, "MEASURED"))
    check("restart: total", val(r["summary"]["container_not_running_total"]), (12.5, "MEASURED"))
    check("restart: operator command recorded", "docker restart" in (r["container_restarts"][0]["operator_command_before"] or ""), True)
    check("restart: no oom", r["container_restarts"][0]["oom_kill_seen_before"], False)

    # 4. missing journal
    d = os.path.join(tmp, "nojournal")
    os.makedirs(d)
    with open(os.path.join(d, "meta.json"), "w") as f:
        json.dump({"since": "x", "until": "y"}, f)
    r = built(d)
    check("missing journal: classification UNKNOWN", r["classification"], "UNKNOWN")
    check("missing journal: totals UNKNOWN", (val(r["summary"]["host_down_total"]), val(r["summary"]["container_not_running_total"])),
          ((None, "UNKNOWN"), (None, "UNKNOWN")))
    check("missing journal: three problems listed", len(r["problems"]), 3)
    check("missing journal: container_now UNKNOWN", r["container_now"]["status"], "UNKNOWN")
    p = subprocess.run([sys.executable, TOOL, "build", d], capture_output=True)
    check("missing journal: build exits 3", p.returncode, 3)
    check("missing journal: text says UNKNOWN", b"classification: UNKNOWN" in p.stdout, True)

    # 5. clock step during boot: new boot's clock reads 2.5 s slow until chrony steps it at +13 s
    j = Journal()
    j.boot(B1, 0)
    std_shutdown(j, B1, 600)
    j.boot(B2, 612)
    j.shift[B2] = -2.5
    j.add(612, B2, "kernel", "Linux version 6.8.0-fixture (x86_64)")
    j.add(616.5, B2, "systemd", "Reached target network-online.target - Network is Online.")
    j.add(619.5, B2, "systemd", "Started docker-%s.scope - libcontainer container %s." % (CID, CID))
    j.step(B2, 2.5)
    j.add(625, B2, "chronyd", "System clock was stepped by 2.500000 seconds")
    j.add(672, B2, "validator-healthcheck", "ok: proposing")
    d, events, boots, bad = snapshot(tmp, "step", j, started=started_at(617.0))
    r = built(d)
    rb = r["reboots"][0]
    check("step: step detected", [s["step_s"] for s in boots[1]["clock_steps"]], [2.5])
    check("step: raw host_down from wall clock", val(rb["host_down"]), (1.5, "MEASURED"))
    check("step: corrected host_down", rb["host_down"]["clock_corrected_s"], 4.0)
    check("step: raw and corrected container_not_running",
          (rb["container_not_running"]["value_s"], rb["container_not_running"]["clock_corrected_s"]), (15.5, 18.0))
    check("step: monotonic gap ignores the step", val(rb["boot_to_container_start"]), (7.5, "MEASURED"))
    check("step: monitor gap ignores the step", val(rb["container_start_to_first_monitor_check"]), (52.5, "MEASURED"))
    check("step: total corrected", r["summary"]["host_down_total"]["clock_corrected_s"], 4.0)
    check("step: step total reported", rb["clock_step_total_s"], 2.5)
    check("step: container_now within tolerance", r["container_now"]["matches_last_start_in_window"], "YES")

    # 5b. clock stepped backwards
    j = Journal()
    j.boot(B1, 0)
    std_shutdown(j, B1, 600)
    j.boot(B2, 612)
    j.shift[B2] = 1.25
    j.add(612, B2, "kernel", "Linux version 6.8.0-fixture (x86_64)")
    j.add(619.5, B2, "systemd", "Started docker-%s.scope - libcontainer container %s." % (CID, CID))
    j.step(B2, -1.25)
    j.add(625, B2, "chronyd", "System clock was stepped by -1.250000 seconds")
    d, events, boots, bad = snapshot(tmp, "stepback", j, started=started_at(619.5))
    rb = built(d)["reboots"][0]
    check("step back: sign kept", boots[1]["clock_steps"][0]["step_s"], -1.25)
    check("step back: raw and corrected host_down", (rb["host_down"]["value_s"], rb["host_down"]["clock_corrected_s"]), (5.25, 4.0))

    # 5c. a 50 ms wobble is not a step
    j = Journal()
    j.boot(B1, 0)
    j.add(10, B1, "validator-healthcheck", "ok")
    j.step(B1, 0.05)
    j.add(20, B1, "validator-healthcheck", "ok")
    d, events, boots, bad = snapshot(tmp, "wobble", j, started=started_at(1))
    check("wobble: below threshold, no step", boots[0]["clock_steps"], [])

    # 6. quiet window
    j = Journal()
    j.boot(B1, 0)
    for t in (100, 400, 700):
        j.add(t, B1, "validator-healthcheck", "ok: proposing")
    j.add(500, B1, "cron", "unrelated line")
    d, events, boots, bad = snapshot(tmp, "quiet", j, started=started_at(-5000))
    r = built(d)
    check("quiet: classification", r["classification"], "no_incident")
    check("quiet: totals are zero", (val(r["summary"]["host_down_total"]), val(r["summary"]["container_not_running_total"])),
          ((0.0, "MEASURED"), (0.0, "MEASURED")))
    check("quiet: unrelated line read but not kept", (boots[0]["entries"], len(events)), (4, 3))
    check("quiet: container_now cannot be matched", r["container_now"]["matches_last_start_in_window"], "UNKNOWN")

    # 7. container never came back after the reboot
    j = Journal()
    j.boot(B1, 0)
    std_shutdown(j, B1, 600)
    std_boot(j, B2, 612, container=False)
    d, *_ = snapshot(tmp, "noreturn", j, started=started_at(-100))
    r = built(d)
    rb = r["reboots"][0]
    check("no return: still a clean reboot", r["classification"], "clean_reboot")
    check("no return: host_down measured", val(rb["host_down"]), (4.0, "MEASURED"))
    check("no return: container_not_running UNKNOWN", val(rb["container_not_running"]), (None, "UNKNOWN"))
    check("no return: total UNKNOWN", val(r["summary"]["container_not_running_total"]), (None, "UNKNOWN"))
    check("no return: boot_to_container_start UNKNOWN", val(rb["boot_to_container_start"]), (None, "UNKNOWN"))
    check("no return: monitor gap UNKNOWN", val(rb["container_start_to_first_monitor_check"]), (None, "UNKNOWN"))

    # 8. two reboots in one window (clean, then crash)
    j = Journal()
    j.boot(B1, 0)
    std_shutdown(j, B1, 600)
    std_boot(j, B2, 612)
    j.add(900, B2, "validator-healthcheck", "ok: proposing")
    std_boot(j, B3, 930)
    d, *_ = snapshot(tmp, "two", j, started=started_at(937.5))
    r = built(d)
    check("two reboots: count", r["summary"]["reboots"], 2)
    check("two reboots: mixed classification", r["classification"], "mixed:clean_reboot+crash_reboot")
    check("two reboots: host_down parts", [val(x["host_down"]) for x in r["reboots"]], [(4.0, "MEASURED"), (30.0, "UPPER_BOUND")])
    check("two reboots: host_down total", val(r["summary"]["host_down_total"]), (34.0, "UPPER_BOUND"))
    check("two reboots: container total", val(r["summary"]["container_not_running_total"]), (55.5, "UPPER_BOUND"))
    check("two reboots: monitor of boot 2 not used for boot 3",
          val(r["reboots"][1]["container_start_to_first_monitor_check"]), (52.5, "MEASURED"))

    # 9. no monitoring line after boot
    j = Journal()
    j.boot(B1, 0)
    std_shutdown(j, B1, 600)
    std_boot(j, B2, 612, monitor=False)
    d, *_ = snapshot(tmp, "nomon", j, started=started_at(619.5))
    rb = built(d)["reboots"][0]
    check("no monitor: gap UNKNOWN", val(rb["container_start_to_first_monitor_check"]), (None, "UNKNOWN"))
    check("no monitor: other metrics still measured", val(rb["container_not_running"]), (18.0, "MEASURED"))

    # 9b. a monitoring line from before the container start is not the first check
    j = Journal()
    j.boot(B1, 0)
    std_shutdown(j, B1, 600)
    std_boot(j, B2, 612, monitor=False)
    j.add(615, B2, "validator-healthcheck", "ALERT: node not answering")
    j.add(700, B2, "validator-healthcheck", "ok: proposing")
    d, *_ = snapshot(tmp, "earlymon", j, started=started_at(619.5))
    rb = built(d)["reboots"][0]
    check("early monitor: first check is the one after the start",
          (rb["container_start_to_first_monitor_check"]["value_s"], rb["first_monitor_check_text"]), (80.5, "ok: proposing"))

    # 10. docker inspect not available
    j = Journal()
    j.boot(B1, 0)
    std_shutdown(j, B1, 600)
    std_boot(j, B2, 612)
    d, *_ = snapshot(tmp, "nodocker", j, container={"available": False, "error": "permission denied"}, cid="")
    r = built(d)
    check("no docker: container_now UNKNOWN", (r["container_now"]["status"], r["container_now"]["value_s"]), ("UNKNOWN", None))
    check("no docker: problem listed", r["problems"], ["container.json: docker inspect not available"])
    check("no docker: wildcard id still finds the container lines", val(r["reboots"][0]["container_not_running"]), (18.0, "MEASURED"))
    check("no docker: text renders", "container now: UNKNOWN" in it.render(r), True)

    # 11. container was started again after the window
    j = Journal()
    j.boot(B1, 0)
    std_shutdown(j, B1, 600)
    std_boot(j, B2, 612)
    d, *_ = snapshot(tmp, "later", j, started=started_at(90000))
    r = built(d)
    check("later restart: container_now does not match", r["container_now"]["matches_last_start_in_window"], "NO")
    check("later restart: tolerance edge 5.0 s is YES",
          built(snapshot(tmp, "edge", j, started=started_at(624.5))[0])["container_now"]["matches_last_start_in_window"], "YES")
    check("later restart: 5.1 s is NO",
          built(snapshot(tmp, "edge2", j, started=started_at(624.6))[0])["container_now"]["matches_last_start_in_window"], "NO")
    check("later restart: unparseable StartedAt is UNKNOWN",
          built(snapshot(tmp, "edge3", j, started="0001-01-01T00:00:00Z")[0])["container_now"]["matches_last_start_in_window"], "UNKNOWN")

    # 12. OOM kill, then the container comes back in the same boot
    j = Journal()
    j.boot(B1, 0)
    j.add(300, B1, "kernel", "Out of memory: Killed process 4242 (validatord) total-vm:1kB")
    j.add(300.5, B1, "systemd", "docker-%s.scope: Deactivated successfully." % CID)
    j.add(303.0, B1, "systemd", "Started docker-%s.scope - libcontainer container %s." % (CID, CID))
    d, *_ = snapshot(tmp, "oom", j, started=started_at(303))
    r = built(d)
    check("oom: classification", r["classification"], "container_restart")
    check("oom: flag set", r["container_restarts"][0]["oom_kill_seen_before"], True)
    check("oom: no operator command", r["container_restarts"][0]["operator_command_before"], None)
    check("oom: duration", val(r["container_restarts"][0]["container_not_running"]), (2.5, "MEASURED"))

    # 13. container stopped and still down at the end of the window
    j = Journal()
    j.boot(B1, 0)
    j.add(100, B1, "sudo", "  op : PWD=/ ; USER=root ; COMMAND=/usr/bin/docker stop validator")
    j.add(101, B1, "systemd", "docker-%s.scope: Deactivated successfully." % CID)
    d, *_ = snapshot(tmp, "stopped", j, started=started_at(-500))
    r = built(d)
    check("stopped: classification", r["classification"], "container_stopped")
    check("stopped: duration UNKNOWN", val(r["summary"]["container_not_running_total"]), (None, "UNKNOWN"))

    # 14. window starts after the request: stop lines but no request line
    j = Journal()
    j.boot(B1, 0)
    std_shutdown(j, B1, 600, request=False)
    std_boot(j, B2, 612)
    d, *_ = snapshot(tmp, "noreq", j, started=started_at(619.5))
    r = built(d)
    check("no request line: classification", r["classification"], "reboot_without_request_line")
    check("no request line: shutdown_duration UNKNOWN", val(r["reboots"][0]["shutdown_duration"]), (None, "UNKNOWN"))
    check("no request line: host_down still measured", val(r["reboots"][0]["host_down"]), (4.0, "MEASURED"))

    # 14b. shutdown lines but the container stop line is missing: upper bound, not a guess
    j = Journal()
    j.boot(B1, 0)
    std_shutdown(j, B1, 600, container=False)
    std_boot(j, B2, 612)
    d, *_ = snapshot(tmp, "nocstop", j, started=started_at(619.5))
    rb = built(d)["reboots"][0]
    check("no container stop line: upper bound from last old-boot entry", val(rb["container_not_running"]), (11.5, "UPPER_BOUND"))

    # 15. redaction
    red = it.redact("from " + IP_A + " port 22 fe80:0:0:0:1:2:3:4 aa:bb:cc:dd:ee:ff SHA256:" + "Ab1+" * 10 + "x "
                    + "n" + "H" * 51 + " on " + HOST + " id " + CID, HOST)
    check("redact: IPv4", IP_A in red, False)
    check("redact: IPv6", "fe80:" in red, False)
    check("redact: MAC", "aa:bb:cc" in red, False)
    check("redact: key fingerprint", "Ab1+" in red, False)
    check("redact: base58 key", "HHHHHHHH" in red, False)
    check("redact: hostname", HOST in red, False)
    check("redact: container id shortened", (CID in red, CID[:12] in red), (False, True))
    check("redact: exact output", red, "from <ip> port 22 <ip6> <mac> <fingerprint> <key> on <host> id " + CID[:12])
    check("redact: version numbers survive", it.redact("Linux version 6.8.0-1018 chrony 4.5"), "Linux version 6.8.0-1018 chrony 4.5")
    j = Journal()
    j.boot(B1, 0)
    j.add(5, B1, "chronyd", "Selected source " + IP_B)
    d, events, boots, bad = snapshot(tmp, "red", j, started=started_at(1))
    check("redact: applied to stored events", events[0]["msg"], "Selected source <ip>")

    # 16. journal filter details
    j = Journal()
    j.boot(B1, 0)
    j.add(1, B1, "systemd", "Started docker-%s.scope - libcontainer container." % OTHER)
    j.add(2, B1, "systemd", "Started docker-%s.scope - libcontainer container." % CID)
    j.add(3, B1, "x", "", raw="not json at all")
    j.add(4, B1, "x", "", raw=json.dumps({"MESSAGE": "no timestamp"}))
    j.lines.append(json.dumps({"__REALTIME_TIMESTAMP": str(BASE + 5000000), "__MONOTONIC_TIMESTAMP": "6000000",
                               "_BOOT_ID": B1, "SYSLOG_IDENTIFIER": "systemd-logind",
                               "MESSAGE": list(b"System is rebooting.")}))
    j.add(6, B1, "systemd", "Finished validator-healthcheck.service - check.")
    j.add(7, B1, "sudo", "  op : COMMAND=/usr/bin/systemctl start validator-healthcheck")
    j.add(8, B1, "sudo", "  op : COMMAND=/usr/bin/docker inspect validator")
    j.add(9, B1, "sudo", "  op : COMMAND=/usr/sbin/shutdown -r now")
    j.lines.append("")
    d, events, boots, bad = snapshot(tmp, "filter", j, started=started_at(2))
    check("filter: unparsed lines counted", bad, 2)
    check("filter: entries read", boots[0]["entries"], 7)
    check("filter: kept kinds", [e["kind"] for e in events], ["container_started", "shutdown_requested", "shutdown_requested"])
    check("filter: other container ignored when the id is known", sum(OTHER[:12] in e["msg"] for e in events), 0)
    check("filter: byte-list message decoded", events[1]["msg"], "System is rebooting.")
    check("filter: systemd/sudo lines never count as monitoring", sum(e["kind"] == "monitor_check" for e in events), 0)
    wide = it.compile_rules(CID, r".")            # an operator regex that matches every identifier
    check("filter: a catch-all monitor regex still skips systemd, sudo and kernel",
          [it.classify(i, "some line", wide) for i in ("systemd", "sudo", "kernel", "my-check")],
          [None, None, None, "monitor_check"])
    check("filter: first/last times", (boots[0]["first_us"] - BASE, boots[0]["last_us"] - BASE), (1000000, 9000000))

    # 17. unit checks
    check("unit: parse_iso nanoseconds", it.parse_iso("2030-03-17T17:46:40.123456789Z"), 1900000000123456)
    check("unit: parse_iso zero time is None", it.parse_iso("0001-01-01T00:00:00Z"), None)
    check("unit: parse_iso junk is None", it.parse_iso("yesterday"), None)
    check("unit: iso round trip", it.iso(1900000000123456), "2030-03-17T17:46:40.123456Z")
    check("unit: dur with a missing end", it.dur(None, 5), None)

    # 18. collect end to end with stub commands
    bindir = os.path.join(tmp, "bin")
    os.makedirs(bindir)
    j = Journal()
    j.boot(B1, 0)
    std_shutdown(j, B1, 600)
    std_boot(j, B2, 612)
    raw = os.path.join(tmp, "raw.jsonl")
    with open(raw, "w") as f:
        f.write("\n".join(j.lines) + "\n")

    def stub(name, body):
        p = os.path.join(bindir, name)
        with open(p, "w") as f:
            f.write("#!/bin/sh\n" + body + "\n")
        os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR)
        return p

    jok = stub("journalctl-ok", 'cat "%s"' % raw)
    jfail = stub("journalctl-fail", "echo 'No journal files were opened due to insufficient permissions.' >&2; exit 1")
    jempty = stub("journalctl-empty", "exit 0")
    dok = stub("docker-ok", "echo '%s|running|%s|0001-01-01T00:00:00Z|0|false|0'" % (CID, started_at(619.45)))
    dfail = stub("docker-fail", "echo 'permission denied' >&2; exit 1")

    def collect(name, jc, dc):
        out = os.path.join(tmp, name)
        p = subprocess.run([sys.executable, TOOL, "collect", "--since", "a", "--until", "b", "--container", "validator",
                            "--journalctl-cmd", jc, "--docker-cmd", dc, "--out", out], capture_output=True)
        return out, p.returncode

    out, rc = collect("e2e", jok, dok)
    r = built(out)
    check("collect: exit 0", rc, 0)
    check("collect: files written", sorted(os.listdir(out)), ["boots.json", "container.json", "journal.jsonl", "meta.json"])
    check("collect: build agrees with the direct fixture", (r["classification"], val(r["reboots"][0]["host_down"]),
          val(r["reboots"][0]["container_not_running"]), r["container_now"]["matches_last_start_in_window"]),
          ("clean_reboot", (4.0, "MEASURED"), (18.0, "MEASURED"), "YES"))
    with open(os.path.join(out, "container.json")) as f:
        check("collect: container id stored short", json.load(f)["id"], CID[:12])
    with open(os.path.join(out, "journal.jsonl")) as f:
        body = f.read()
    check("collect: no full container id or hostname in the snapshot", (CID in body, HOST in body), (False, False))
    with open(os.path.join(out, "meta.json")) as f:
        meta = json.load(f)
    check("collect: meta counts", (meta["journal"]["entries_read"], meta["journal"]["events_kept"]), (14, 14))

    out, rc = collect("e2e-jfail", jfail, dok)
    r = built(out)
    check("collect: journalctl failure exits 2", rc, 2)
    check("collect: no journal file left behind", os.path.exists(os.path.join(out, "journal.jsonl")), False)
    check("collect: build of that snapshot is UNKNOWN", r["classification"], "UNKNOWN")

    out, rc = collect("e2e", jfail, dok)          # same folder as the good run above
    check("collect: a failed re-run removes the old journal files",
          (rc, sorted(os.listdir(out))), (2, ["container.json", "meta.json"]))

    out, rc = collect("e2e-dfail", jok, dfail)
    r = built(out)
    check("collect: docker failure still collects the journal", (rc, r["classification"]), (0, "clean_reboot"))
    check("collect: docker failure gives container_now UNKNOWN", r["container_now"]["status"], "UNKNOWN")

    out, rc = collect("e2e-empty", jempty, dok)
    r = built(out)
    check("collect: empty window builds to UNKNOWN", (rc, r["classification"]), (0, "UNKNOWN"))
    check("collect: empty window names the problem", r["problems"], ["no journal entries in the window"])

    out, rc = collect("e2e-missing-bin", os.path.join(bindir, "nope"), dok)
    check("collect: missing journalctl exits 2", rc, 2)

    # 19. build writes files and prints the hash
    d = os.path.join(tmp, "clean")
    jo, to = os.path.join(tmp, "r.json"), os.path.join(tmp, "r.txt")
    p = subprocess.run([sys.executable, TOOL, "build", d, "--json-out", jo, "--text-out", to], capture_output=True)
    with open(jo, "rb") as f:
        h = hashlib.sha256(f.read()).hexdigest()
    check("build: exit 0 and hash line matches the file", (p.returncode, ("result sha256: %s" % h).encode() in p.stdout), (0, True))
    with open(to) as f:
        check("build: text file has the timeline header", "UTC" in f.read(), True)
    with open(os.path.join(d, "journal.jsonl"), "a") as f:
        f.write('{"kind": "x"}\n')
    check("build: a damaged journal line gives UNKNOWN, not a crash", built(d)["classification"], "UNKNOWN")


if __name__ == "__main__":
    sys.exit(main())
