#!/usr/bin/env python3
"""Offline self-test for pf_container_audit.py (stdlib only, no Docker).

1. good.json must come out overall PASS (every row PASS).
2. Every bad_*.json must turn exactly its target check to the expected
   status while all other rows stay PASS (negative controls).
3. An oversized --log-size must turn json_log_size to FAIL.
4. Leak tests: the Env sentinel from the fixtures and a fake validator key
   injected at run time must not appear in any output (JSON, text, sanitized
   dump).
Exit 0 only if every case passes."""
import io
import json
import os
import sys
import contextlib
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import pf_container_audit as A  # noqa: E402

FX = os.path.join(HERE, "fixtures")
ENV_SENTINEL = "VALIDATOR_TOKEN_SENTINEL_DO_NOT_PRINT"
FAKE_KEY = "n" + "FAKEKEY" + "x" * 44          # key-shaped, built at run time

EXPECT = {  # fixture -> (check, expected status)
    "bad_state": ("state", "FAIL"),
    "bad_restart_policy": ("restart_policy", "FAIL"),
    "bad_log_rotation": ("log_rotation", "FAIL"),
    "bad_memory_limit": ("memory_limit", "WARN"),
    "bad_cpu_limit": ("cpu_limit", "WARN"),
    "bad_healthcheck": ("healthcheck", "WARN"),
    "bad_privileged": ("privileged", "FAIL"),
    "bad_cap_add": ("cap_add", "FAIL"),
    "bad_network_mode": ("network_mode", "WARN"),
    "bad_admin_ports": ("admin_ports", "FAIL"),
    "bad_mounts": ("mounts", "FAIL"),
    "bad_image_pin": ("image_pin", "WARN"),
    "bad_restart_count": ("restart_count", "FAIL"),
    "bad_oom_killed": ("oom_killed", "FAIL"),
}
SMALL_LOG = "1000"


def run(args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = A.main(args)
    return rc, out.getvalue()


def statuses(js):
    return {r["check"]: r["status"] for r in json.loads(js)["checks"]}


results, ok_all = [], True


def record(name, ok, detail):
    global ok_all
    ok_all &= ok
    results.append({"case": name, "result": "ok" if ok else "FAILED", "detail": detail})


# 1. good fixture
rc, js = run([os.path.join(FX, "good.json"), "--log-size", SMALL_LOG])
st = statuses(js)
record("good.json", rc == 0 and set(st.values()) == {"PASS"} and len(st) == len(A.CHECKS),
       "rc=%d rows=%d statuses=%s" % (rc, len(st), sorted(set(st.values()))))

# 2. negative controls, one per check
for fx, (check, want) in EXPECT.items():
    rc, js = run([os.path.join(FX, fx + ".json"), "--log-size", SMALL_LOG])
    st = statuses(js)
    others = {k: v for k, v in st.items() if k != check and v != "PASS"}
    ok = st.get(check) == want and not others
    record(fx + ".json", ok, "%s=%s (want %s) rc=%d other_non_pass=%s" % (check, st.get(check), want, rc, others))

# 3. log size above max-size, isolated like the fixtures above (only json_log_size may leave PASS)
#    3a via the --log-size override, 3b via the real stat() path: good.json with LogPath pointed at
#    a sparse 500 MiB temp file (no --log-size; sparse = no real disk use).
rc, js = run([os.path.join(FX, "good.json"), "--log-size", str(500 * 1024 ** 2)])
st = statuses(js)
others = {k: v for k, v in st.items() if k != "json_log_size" and v != "PASS"}
record("good.json --log-size 500MiB", st["json_log_size"] == "FAIL" and rc == 2 and not others,
       "json_log_size=%s (want FAIL) rc=%d other_non_pass=%s" % (st["json_log_size"], rc, others))
src = json.load(open(os.path.join(FX, "good.json")))
with tempfile.TemporaryDirectory() as td:
    big = os.path.join(td, "fake-json.log")
    with open(big, "wb") as f:
        f.truncate(500 * 1024 ** 2)
    src[0]["LogPath"] = big
    fx = os.path.join(td, "big_log.json")
    with open(fx, "w") as f:
        json.dump(src, f)
    rc, js = run([fx])
st = statuses(js)
others = {k: v for k, v in st.items() if k != "json_log_size" and v != "PASS"}
record("good.json + 500MiB LogPath (stat)", st["json_log_size"] == "FAIL" and rc == 2 and not others,
       "json_log_size=%s (want FAIL) rc=%d other_non_pass=%s" % (st["json_log_size"], rc, others))

# 4. leak tests: inject a fake key into Cmd, Env and a mount source, then scan every output mode
src = json.load(open(os.path.join(FX, "good.json")))
src[0]["Config"]["Cmd"] += ["--note", FAKE_KEY]
src[0]["Config"]["Env"].append("VALIDATION_SEED=" + FAKE_KEY)
src[0]["Mounts"][1]["Name"] = "vol-" + FAKE_KEY
with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as t:
    json.dump(src, t)
try:
    outs = [run([t.name, "--log-size", SMALL_LOG])[1],
            run([t.name, "--log-size", SMALL_LOG, "--format", "text"])[1],
            run([t.name, "--dump-sanitized"])[1]]
finally:
    os.unlink(t.name)
blob = "\n".join(outs)
record("leak: Env sentinel absent", ENV_SENTINEL not in blob and "VALIDATOR_TOKEN" not in blob,
       "found" if ENV_SENTINEL in blob else "absent in json/text/sanitized output")
record("leak: fake n-key redacted", FAKE_KEY not in blob and "n<redacted-key>" in blob,
       "raw key %s; redaction marker %s" % ("FOUND" if FAKE_KEY in blob else "absent",
                                            "present" if "n<redacted-key>" in blob else "missing"))
record("leak: no Env key in sanitized dump", '"Env"' not in outs[2], "checked --dump-sanitized")

# 5. bad input
rc, _ = run([os.path.join(FX, "does-not-exist.json")])
record("missing input file -> rc 3", rc == 3, "rc=%d" % rc)

for r in results:
    print("%-7s %-30s %s" % (r["result"], r["case"], r["detail"]))
print("SELFTEST %s: %d/%d cases ok" % ("PASS" if ok_all else "FAIL",
                                       sum(r["result"] == "ok" for r in results), len(results)))
sys.exit(0 if ok_all else 1)
