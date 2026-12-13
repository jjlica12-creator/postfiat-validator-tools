#!/usr/bin/env python3
"""Writes the offline fixtures used by selftest.py into ./fixtures/.
good.json is a synthetic postfiatd container shaped like a real
`docker inspect` (all values invented).  Each bad_*.json changes exactly one
thing so that exactly one check must turn WARN/FAIL (negative control)."""
import copy
import json
import os

D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
os.makedirs(D, exist_ok=True)

# Sentinel: if this string ever appears in tool output, Env handling is broken.
# (selftest.py injects a fake n-key at run time, so no key-shaped string is stored here.)
ENV_SENTINEL = "VALIDATOR_TOKEN_SENTINEL_DO_NOT_PRINT"

GOOD = {
    "Id": "a" * 64,
    "Name": "/postfiatd",
    "Created": "2026-11-01T00:00:00Z",
    "Image": "sha256:" + "b" * 64,
    "LogPath": "/nonexistent/fixture-json.log",
    "RestartCount": 0,
    "State": {"Status": "running", "Running": True, "OOMKilled": False,
              "StartedAt": "2026-11-01T00:00:01Z",
              "Health": {"Status": "healthy"}},
    "Config": {"Image": "example/postfiatd@sha256:" + "c" * 64,
               "Env": ["PATH=/usr/bin", "VALIDATOR_TOKEN=" + ENV_SENTINEL],
               "Cmd": ["--conf", "/etc/postfiatd/postfiatd.cfg"],
               "Healthcheck": {"Test": ["CMD-SHELL", "postfiatd server_info >/dev/null"]},
               "ExposedPorts": {"2559/tcp": {}, "5005/tcp": {}}},
    "HostConfig": {"RestartPolicy": {"Name": "unless-stopped", "MaximumRetryCount": 0},
                   "LogConfig": {"Type": "json-file", "Config": {"max-size": "100m", "max-file": "10"}},
                   "Memory": 8 * 1024 ** 3, "NanoCpus": 0, "CpuQuota": 0, "CpuPeriod": 0,
                   "Privileged": False, "CapAdd": None, "NetworkMode": "postfiatd_default",
                   "PortBindings": {"2559/tcp": [{"HostIp": "", "HostPort": "2559"}],
                                    "5005/tcp": [{"HostIp": "127.0.0.1", "HostPort": "5005"}]},
                   "PublishAllPorts": False},
    "Mounts": [{"Type": "bind", "Source": "/opt/postfiatd/postfiatd.cfg",
                "Destination": "/etc/postfiatd/postfiatd.cfg", "RW": False},
               {"Type": "volume", "Name": "postfiatd_data",
                "Destination": "/var/lib/postfiatd/db", "RW": True}],
}


def variant(fn):
    c = copy.deepcopy(GOOD)
    fn(c)
    return c


BAD = {
    "bad_state":          lambda c: c["State"].update(Status="exited", Running=False),
    "bad_restart_policy": lambda c: c["HostConfig"]["RestartPolicy"].update(Name="no"),
    "bad_log_rotation":   lambda c: c["HostConfig"]["LogConfig"].update(Config={}),
    "bad_memory_limit":   lambda c: c["HostConfig"].update(Memory=0),
    "bad_cpu_limit":      lambda c: c["HostConfig"].update(NanoCpus=500000000),
    "bad_healthcheck":    lambda c: (c["Config"].pop("Healthcheck"), c["State"].pop("Health")),
    "bad_privileged":     lambda c: c["HostConfig"].update(Privileged=True),
    "bad_cap_add":        lambda c: c["HostConfig"].update(CapAdd=["SYS_ADMIN"]),
    "bad_network_mode":   lambda c: c["HostConfig"].update(NetworkMode="host"),
    "bad_admin_ports":    lambda c: c["HostConfig"]["PortBindings"].update(
                              {"5005/tcp": [{"HostIp": "0.0.0.0", "HostPort": "5005"}]}),
    "bad_mounts":         lambda c: c["Mounts"].append({"Type": "bind", "Source": "/var/run/docker.sock",
                                                        "Destination": "/var/run/docker.sock", "RW": True}),
    "bad_image_pin":      lambda c: c["Config"].update(Image="example/postfiatd:testnet-light-latest"),
    "bad_restart_count":  lambda c: c.update(RestartCount=9),
    "bad_oom_killed":     lambda c: c["State"].update(OOMKilled=True),
}

with open(os.path.join(D, "good.json"), "w") as f:
    json.dump([GOOD], f, indent=1)
for name, fn in BAD.items():
    with open(os.path.join(D, name + ".json"), "w") as f:
        json.dump([variant(fn)], f, indent=1)
print("wrote %d fixtures to %s" % (1 + len(BAD), D))
