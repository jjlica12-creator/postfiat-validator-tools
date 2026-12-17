#!/usr/bin/env python3
"""selftest.py - offline fixture tests for host_drift.py (standard library only).

Every case builds a small fake host tree in a temp folder, takes a baseline
snapshot, applies one named change, takes a second snapshot and compares.
The expected status of EVERY item is checked: items not named in `expect`
must be UNCHANGED. Each case also checks that no secret content (canary
strings) and no secret hash reaches a snapshot or result.

Run:  python3 selftest.py            (exit 0 = all cases pass)
Set HOST_DRIFT_SCRIPT to test another copy of the tool (used by mutants.py).
"""
import contextlib
import importlib.util
import io
import json
import os
import shlex
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.environ.get("HOST_DRIFT_SCRIPT", os.path.join(HERE, "host_drift.py"))
spec = importlib.util.spec_from_file_location("host_drift_under_test", SCRIPT)
hd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hd)

CANARIES = ["CANARY_SECRET_VALUE_123", "CANARY_TOKEN_456", "CANARY_ENV_789"]
U = "/etc/systemd/system/"
SVC = "file:" + U + "postfiat-healthcheck.service"
TMR = "file:" + U + "postfiat-memguard.timer"
WANT = "file:" + U + "timers.target.wants/postfiat-memguard.timer"
SCR = "file:/usr/local/bin/postfiat-memguard"
SCR2 = "file:/usr/local/bin/postfiat-healthcheck"
SCRG = "group:/usr/local/bin/postfiat*"
COMPOSE = "file:/opt/postfiatd/docker-compose.yml"
ENV = "secret:/opt/postfiatd/.env"
CFG = "secret:/opt/postfiatd/postfiatd.cfg"
ALERT = "secret:/etc/postfiat/alert.env"

LOOPBACK = ".".join(["127", "0", "0", "1"])      # built from parts: no address literals in the repo
ANY_ADDR = ".".join(["0"] * 4)
INSPECT = {
    "Image": "sha256:" + "ab" * 32,
    "RestartCount": 0,
    "State": {"StartedAt": "2026-01-01T00:00:00.000000000Z"},
    "Config": {"Image": "example/postfiatd:1.0.9", "Cmd": None, "Entrypoint": ["/entrypoint.sh"],
               "User": "", "Env": ["PATH=/usr/bin", "NODE_TOKEN=CANARY_ENV_789"]},
    "HostConfig": {"RestartPolicy": {"Name": "unless-stopped", "MaximumRetryCount": 0},
                   "NetworkMode": "bridge", "Memory": 0, "NanoCpus": 0, "Privileged": False,
                   "CapAdd": None, "LogConfig": {"Type": "json-file", "Config": {"max-size": "100m"}},
                   "PortBindings": {"5005/tcp": [{"HostIp": LOOPBACK, "HostPort": "5005"}]}},
    "Mounts": [{"Type": "bind", "Source": "/opt/postfiatd/postfiatd.cfg",
                "Destination": "/etc/postfiatd/postfiatd.cfg", "RW": False}],
}
FAKE_DOCKER = """#!/bin/sh
D="$(dirname "$0")/docker"
case "$1" in
  inspect) cat "$D/inspect.json" 2>/dev/null || exit 1 ;;
  version) cat "$D/version.txt" 2>/dev/null || exit 1 ;;
  *) exit 64 ;;
esac
"""


def w(T, path, text, mode=0o644):
    real = T + "/root" + path
    os.makedirs(os.path.dirname(real), exist_ok=True)
    with open(real, "w") as f:
        f.write(text)
    os.chmod(real, mode)


def rp(T, path):
    return T + "/root" + path


def build(T):
    w(T, U + "postfiat-healthcheck.service", "[Service]\nExecStart=/usr/local/bin/postfiat-healthcheck\n")
    w(T, U + "postfiat-healthcheck.timer", "[Timer]\nOnCalendar=*:0/5\n")
    w(T, U + "postfiat-memguard.service", "[Service]\nExecStart=/usr/local/bin/postfiat-memguard\n")
    w(T, U + "postfiat-memguard.timer", "[Timer]\nOnCalendar=*:0/2\n")
    os.makedirs(rp(T, U + "timers.target.wants"))
    os.makedirs(rp(T, U + "multi-user.target.wants"))
    for n in ("postfiat-healthcheck.timer", "postfiat-memguard.timer"):
        os.symlink(U + n, rp(T, U + "timers.target.wants/" + n))
    w(T, "/usr/local/bin/postfiat-healthcheck", "#!/bin/sh\necho health\n", 0o755)
    w(T, "/usr/local/bin/postfiat-memguard", "#!/bin/sh\necho guard\n", 0o755)
    os.makedirs(rp(T, "/etc/docker"))
    w(T, "/etc/ssh/sshd_config.d/10-hardening.conf", "PermitRootLogin no\n")
    w(T, "/etc/apt/apt.conf.d/20auto-upgrades", 'APT::Periodic::Unattended-Upgrade "1";\n')
    w(T, "/opt/postfiatd/docker-compose.yml", "services:\n  postfiatd:\n    image: example/postfiatd:1.0.9\n")
    w(T, "/opt/postfiatd/.env", "TOKEN=CANARY_TOKEN_456\n", 0o600)
    w(T, "/opt/postfiatd/postfiatd.cfg", "[validator_token]\nCANARY_SECRET_VALUE_123\n", 0o600)
    w(T, "/etc/postfiat/alert.env", "BOT=CANARY_TOKEN_456\n", 0o600)
    w(T, "/proc/sys/kernel/osrelease", "7.0.0-1018-test\n")
    os.makedirs(T + "/docker")
    set_inspect(T, INSPECT)
    with open(T + "/docker/version.txt", "w") as f:
        f.write("29.1.3\n")
    with open(T + "/fake_docker.sh", "w") as f:
        f.write(FAKE_DOCKER)


def set_inspect(T, doc):
    with open(T + "/docker/inspect.json", "w") as f:
        json.dump([doc], f)


def inspect_edit(fn):
    def mut(T):
        doc = json.loads(json.dumps(INSPECT))
        fn(doc)
        set_inspect(T, doc)
    return mut


def append(path, text="# edited\n"):
    def mut(T):
        with open(rp(T, path), "a") as f:
            f.write(text)
    return mut


def remove(path):
    return lambda T: os.remove(rp(T, path))


def chmod(path, mode):
    return lambda T: os.chmod(rp(T, path), mode)


def create(path, text, mode=0o644):
    return lambda T: w(T, path, text, mode)


def rewrite_secret(path, text, mtime_shift_ns):
    """Rewrite a secret and set its mtime to (old mtime + shift)."""
    def mut(T):
        real = rp(T, path)
        st = os.stat(real)
        with open(real, "w") as f:
            f.write(text)
        os.utime(real, ns=(st.st_atime_ns, st.st_mtime_ns + mtime_shift_ns))
    return mut


def touch(path):
    def mut(T):
        st = os.stat(rp(T, path))
        os.utime(rp(T, path), ns=(st.st_atime_ns, st.st_mtime_ns + 7_000_000_000))
    return mut


def retarget(path, target):
    def mut(T):
        os.remove(rp(T, path))
        os.symlink(target, rp(T, path))
    return mut


def both(*fns):
    def mut(T):
        for fn in fns:
            fn(T)
    return mut


def edit_snapshot(item_id, field, delta):
    def ed(snap):
        snap["items"][item_id][field] += delta
    return ed


def set_field(d, dotted, value):
    keys = dotted.split(".")
    for k in keys[:-1]:
        d = d[k]
    d[keys[-1]] = value


def del_field(d, dotted):
    keys = dotted.split(".")
    for k in keys[:-1]:
        d = d[k]
    del d[keys[-1]]


ALL_CONTAINER = {"fact:" + f: ("UNKNOWN", ["state:ok->unknown"]) for f in hd.CONTAINER_FACTS}
ALL_CONTAINER["fact:docker.server_version"] = ("UNCHANGED", [])
ALL_CONTAINER_BOTH = {"fact:" + f: ("UNKNOWN", ["state:unknown->unknown"]) for f in hd.CONTAINER_FACTS}


def check_secret_wins(a, b, res):
    for snap in (a, b):
        if "file:/opt/postfiatd/postfiatd.cfg" in snap["items"] or "file:/opt/postfiatd/.env" in snap["items"]:
            return "a secret path was fingerprinted as a normal file"
        if CFG not in snap["items"] or ENV not in snap["items"]:
            return "secret item missing"
        if "file:/opt/postfiatd/docker-compose.yml" not in snap["items"]:
            return "compose file missing"
    return None


WIDE = {"hashed_globs": hd.DEFAULT_CONFIG["hashed_globs"] + ["/opt/postfiatd/*"]}

# name, keyword arguments: pre (before baseline), mut (between snapshots), edit (edit current
# snapshot.json), expect {item id: (status, changed)}, rc
CASES = [
    ("identical_host", dict(expect={SVC: ("UNCHANGED", []), ENV: ("UNCHANGED", [])}, rc=0)),
    ("changed_unit_file", dict(mut=append(U + "postfiat-healthcheck.service"),
                               expect={SVC: ("CHANGED", ["sha256"])}, rc=1)),
    ("removed_timer", dict(mut=remove(U + "postfiat-memguard.timer"),
                           expect={TMR: ("REMOVED", []), WANT: ("UNCHANGED", [])}, rc=1)),
    ("added_script", dict(mut=create("/usr/local/bin/postfiat-new-helper", "#!/bin/sh\n", 0o755),
                          expect={"file:/usr/local/bin/postfiat-new-helper": ("ADDED", [])}, rc=1)),
    ("changed_image_digest", dict(mut=inspect_edit(lambda d: set_field(d, "Image", "sha256:" + "cd" * 32)),
                                  expect={"fact:container.image_id": ("CHANGED", ["value"])}, rc=1)),
    ("secret_permission_change", dict(mut=chmod("/opt/postfiatd/postfiatd.cfg", 0o644),
                                      expect={CFG: ("CHANGED", ["mode"])}, rc=1)),
    ("unreadable_item", dict(mut=chmod("/usr/local/bin/postfiat-memguard", 0o000),
                             expect={SCR: ("UNKNOWN", ["state:ok->unreadable"])}, rc=2, needs_nonroot=True)),
    ("unreadable_item_in_both", dict(pre=chmod("/usr/local/bin/postfiat-memguard", 0o000),
                                     expect={SCR: ("UNKNOWN", ["state:unreadable->unreadable"])}, rc=2,
                                     needs_nonroot=True)),
    ("unreadable_then_readable", dict(pre=chmod("/usr/local/bin/postfiat-memguard", 0o000),
                                      mut=chmod("/usr/local/bin/postfiat-memguard", 0o755),
                                      expect={SCR: ("UNKNOWN", ["state:unreadable->ok"])}, rc=2,
                                      needs_nonroot=True)),
    ("required_file_absent_in_both", dict(pre=remove("/opt/postfiatd/docker-compose.yml"),
                                          expect={COMPOSE: ("UNKNOWN", ["absent-in-both"])}, rc=2)),
    ("required_file_removed", dict(mut=remove("/opt/postfiatd/docker-compose.yml"),
                                   expect={COMPOSE: ("REMOVED", [])}, rc=1)),
    ("required_file_added", dict(pre=remove("/opt/postfiatd/docker-compose.yml"),
                                 mut=create("/opt/postfiatd/docker-compose.yml", "services: {}\n"),
                                 expect={COMPOSE: ("ADDED", [])}, rc=1)),
    ("unlistable_group", dict(mut=chmod("/usr/local/bin", 0o000),
                              expect={SCRG: ("UNKNOWN", ["group-not-listable"]),
                                      SCR: ("UNKNOWN", ["group-not-listable"]),
                                      SCR2: ("UNKNOWN", ["group-not-listable"])}, rc=2, needs_nonroot=True)),
    ("unlistable_secret_dir_in_both", dict(pre=chmod("/etc/postfiat", 0o000),
                                           expect={"group:/etc/postfiat/*": ("UNKNOWN", ["group-not-listable"])},
                                           rc=2, needs_nonroot=True, absent_ids=[ALERT])),
    ("docker_unavailable", dict(mut=lambda T: os.remove(T + "/docker/inspect.json"),
                                expect=ALL_CONTAINER, rc=2)),
    ("docker_unavailable_in_both", dict(pre=lambda T: os.remove(T + "/docker/inspect.json"),
                                        expect=ALL_CONTAINER_BOTH, rc=2)),
    ("docker_version_unavailable", dict(mut=lambda T: os.remove(T + "/docker/version.txt"),
                                        expect={"fact:docker.server_version": ("UNKNOWN", ["state:ok->unknown"])},
                                        rc=2)),
    ("inspect_field_missing", dict(mut=inspect_edit(lambda d: del_field(d, "HostConfig.RestartPolicy")),
                                   expect={"fact:container.restart_policy": ("UNKNOWN", ["state:ok->unknown"])},
                                   rc=2)),
    ("kernel_file_unreadable", dict(mut=remove("/proc/sys/kernel/osrelease"),
                                    expect={"fact:kernel.release": ("UNKNOWN", ["state:ok->unknown"])}, rc=2)),
    ("unit_mode_change", dict(mut=chmod(U + "postfiat-healthcheck.service", 0o755),
                              expect={SVC: ("CHANGED", ["mode"])}, rc=1)),
    ("touch_only_unit", dict(mut=touch(U + "postfiat-healthcheck.service"),
                             expect={SVC: ("UNCHANGED", [])}, rc=0)),
    ("secret_size_change", dict(mut=rewrite_secret("/opt/postfiatd/.env", "TOKEN=CANARY_TOKEN_456_longer\n", 0),
                                expect={ENV: ("CHANGED", ["size"])}, rc=1)),
    ("secret_mtime_change", dict(mut=rewrite_secret("/opt/postfiatd/.env", "TOKEN=CANARY_TOKEN_456\n", 5_000_000_000),
                                 expect={ENV: ("CHANGED", ["mtime_ns"])}, rc=1)),
    ("limit_secret_same_size_same_mtime", dict(
        mut=rewrite_secret("/opt/postfiatd/.env", "TOKEN=CANARY_TOKEN_457\n", 0),
        expect={ENV: ("UNCHANGED", [])}, rc=0)),
    ("new_secret_file_added", dict(mut=create("/etc/postfiat/extra.env", "X=CANARY_TOKEN_456\n", 0o600),
                                   expect={"secret:/etc/postfiat/extra.env": ("ADDED", [])}, rc=1)),
    ("secret_file_removed", dict(mut=remove("/etc/postfiat/alert.env"), expect={ALERT: ("REMOVED", [])}, rc=1)),
    ("container_restarted", dict(
        mut=inspect_edit(lambda d: (set_field(d, "State.StartedAt", "2026-01-02T03:04:05.000000000Z"),
                                    set_field(d, "RestartCount", 1))),
        expect={"fact:container.started_at": ("CHANGED", ["value"]),
                "fact:container.restart_count": ("CHANGED", ["value"])}, rc=1)),
    ("limit_env_value_change", dict(
        mut=inspect_edit(lambda d: set_field(d, "Config.Env", ["PATH=/usr/bin", "NODE_TOKEN=CANARY_ENV_789_new"])),
        expect={"fact:container.env_names": ("UNCHANGED", [])}, rc=0)),
    ("env_name_added", dict(
        mut=inspect_edit(lambda d: set_field(d, "Config.Env", INSPECT["Config"]["Env"] + ["DEBUG=1"])),
        expect={"fact:container.env_names": ("CHANGED", ["value"])}, rc=1)),
    ("kernel_changed", dict(mut=create("/proc/sys/kernel/osrelease", "7.0.0-1021-test\n"),
                            expect={"fact:kernel.release": ("CHANGED", ["value"])}, rc=1)),
    ("docker_version_changed", dict(mut=lambda T: open(T + "/docker/version.txt", "w").write("29.2.0\n"),
                                    expect={"fact:docker.server_version": ("CHANGED", ["value"])}, rc=1)),
    ("timer_disabled", dict(mut=remove(U + "timers.target.wants/postfiat-memguard.timer"),
                            expect={WANT: ("REMOVED", []), TMR: ("UNCHANGED", [])}, rc=1)),
    ("symlink_retarget", dict(mut=retarget(U + "timers.target.wants/postfiat-memguard.timer", "/dev/null"),
                              expect={WANT: ("CHANGED", ["link_target"])}, rc=1)),
    ("added_unit", dict(mut=create(U + "postfiat-extra.service", "[Service]\nExecStart=/bin/true\n"),
                        expect={"file:" + U + "postfiat-extra.service": ("ADDED", [])}, rc=1)),
    ("added_docker_daemon_json", dict(mut=create("/etc/docker/daemon.json", '{"live-restore": true}\n'),
                                      expect={"file:/etc/docker/daemon.json": ("ADDED", [])}, rc=1)),
    ("file_owner_change", dict(edit=edit_snapshot(SVC, "uid", 1), expect={SVC: ("CHANGED", ["uid"])}, rc=1)),
    ("secret_group_change", dict(edit=edit_snapshot(CFG, "gid", 1), expect={CFG: ("CHANGED", ["gid"])}, rc=1)),
    ("mount_changed", dict(mut=inspect_edit(lambda d: d["Mounts"][0].__setitem__("RW", True)),
                           expect={"fact:container.mounts": ("CHANGED", ["value"])}, rc=1)),
    ("port_binding_opened", dict(
        mut=inspect_edit(lambda d: d["HostConfig"]["PortBindings"]["5005/tcp"][0].__setitem__("HostIp", ANY_ADDR)),
        expect={"fact:container.port_bindings": ("CHANGED", ["value"])}, rc=1)),
    ("drift_and_unknown_together", dict(
        mut=both(append(U + "postfiat-healthcheck.service"), chmod("/usr/local/bin/postfiat-memguard", 0o000)),
        expect={SVC: ("CHANGED", ["sha256"]), SCR: ("UNKNOWN", ["state:ok->unreadable"])}, rc=1,
        needs_nonroot=True)),
    ("secret_wins_over_hashed_glob", dict(config=WIDE, expect={CFG: ("UNCHANGED", []), ENV: ("UNCHANGED", [])},
                                          rc=0, check=check_secret_wins)),
    ("config_mismatch", dict(config_b=WIDE, expect=None, rc=3)),
    ("corrupt_snapshot", dict(corrupt=True, expect=None, rc=3)),
    ("baseline_never_overwritten", dict(overwrite=True, expect=None, rc=3)),
]


def call(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = hd.main(argv)
    return rc, out.getvalue(), err.getvalue()


def restore_modes(T):
    for d, dirs, files in os.walk(T):
        for n in dirs + files:
            p = os.path.join(d, n)
            if not os.path.islink(p):
                try:
                    os.chmod(p, 0o700)
                except OSError:
                    pass


def leak_check(texts, snaps):
    for t in texts:
        for can in CANARIES:
            if can in t:
                return "secret canary %s found in output" % can
    for snap in snaps:
        for iid, it in snap["items"].items():
            if it["kind"] == "secret" and ("sha256" in it or "link_target" in it):
                return "secret item %s carries a content fingerprint" % iid
    return None


def run_case(name, pre=None, mut=None, edit=None, expect=None, rc=0, config=None, config_b=None,
             corrupt=False, overwrite=False, check=None, needs_nonroot=False, absent_ids=()):
    if needs_nonroot and os.geteuid() == 0:
        return "SKIP", "needs a non-root user (root ignores file modes)"
    T = tempfile.mkdtemp(prefix="hostdrift-test-")
    try:
        build(T)
        base_args = ["--root", T + "/root", "--docker-cmd", "sh " + shlex.quote(T + "/fake_docker.sh")]

        def cfg_args(cfg, tag):
            if cfg is None:
                return []
            with open(T + "/cfg-%s.json" % tag, "w") as f:
                json.dump(cfg, f)
            return ["--config", T + "/cfg-%s.json" % tag]
        if pre:
            pre(T)
        r, _, _ = call(["snapshot", "--out", T + "/a"] + base_args + cfg_args(config, "a"))
        if r != 0:
            return "FAIL", "baseline snapshot exit %s" % r
        if overwrite:
            before = open(T + "/a/snapshot.json").read()
            r, _, _ = call(["snapshot", "--out", T + "/a"] + base_args)
            same = open(T + "/a/snapshot.json").read() == before
            if r == rc and same:
                return "PASS", "second snapshot into the same folder: exit %d, baseline file byte-identical" % r
            return "FAIL", "exit %s (want %d), baseline unchanged=%s" % (r, rc, same)
        if mut:
            mut(T)
        r, _, _ = call(["snapshot", "--out", T + "/b"] + base_args + cfg_args(config_b or config, "b"))
        if r != 0:
            return "FAIL", "current snapshot exit %s" % r
        if edit:
            snap = json.load(open(T + "/b/snapshot.json"))
            edit(snap)
            json.dump(snap, open(T + "/b/snapshot.json", "w"), indent=1, sort_keys=True)
        if corrupt:
            text = open(T + "/b/snapshot.json").read()
            open(T + "/b/snapshot.json", "w").write(text[: len(text) // 2])
        r, out, err = call(["compare", T + "/a", T + "/b", "--out", T + "/r", "--all"])
        texts = [open(T + "/a/snapshot.json").read(), open(T + "/b/snapshot.json").read(), out]
        if expect is None:
            if r != rc:
                return "FAIL", "exit %s, want %d" % (r, rc)
            if os.path.exists(T + "/r/result.json"):
                return "FAIL", "a result was written for bad input"
            return "PASS", "exit %d, no result written, message: %s" % (r, err.strip())
        res = json.load(open(T + "/r/result.json"))
        a, b = json.load(open(T + "/a/snapshot.json")), json.load(open(T + "/b/snapshot.json"))
        leak = leak_check(texts + [json.dumps(res)], [a, b])
        if leak:
            return "FAIL", leak
        got = {row["id"]: (row["status"], row["changed"]) for row in res["items"]}
        problems = []
        for iid in expect:
            if iid not in got:
                problems.append("%s missing from result" % iid)
        for iid in absent_ids:
            if iid in got:
                problems.append("%s should not be in the result" % iid)
        for iid, (status, changed) in sorted(got.items()):
            want = expect.get(iid, ("UNCHANGED", []))
            if (status, changed) != (want[0], list(want[1])):
                problems.append("%s got %s%s want %s%s" % (iid, status, changed, want[0], list(want[1])))
        if r != rc or res["exit_code"] != rc:
            problems.append("exit %s (result.json %s), want %d" % (r, res["exit_code"], rc))
        if check:
            msg = check(a, b, res)
            if msg:
                problems.append(msg)
        if problems:
            return "FAIL", "; ".join(problems[:6])
        non = {i: s + ("[%s]" % ",".join(ch) if ch else "") for i, (s, ch) in sorted(got.items()) if s != "UNCHANGED"}
        explicit = sorted(i for i, wv in expect.items() if wv[0] == "UNCHANGED")
        others = sum(1 for i, (s, _) in got.items() if s == "UNCHANGED")
        if len(non) > 4:
            kinds = {}
            for s in non.values():
                kinds[s] = kinds.get(s, 0) + 1
            non_txt = "%d items %s" % (len(non), json.dumps(kinds, sort_keys=True))
        else:
            non_txt = json.dumps(non, sort_keys=True)
        return "PASS", "exit %d verdict %s; non-UNCHANGED %s; asserted UNCHANGED %s; all UNCHANGED items: %d" % (
            r, res["verdict"], non_txt, json.dumps(explicit), others)
    except Exception as e:      # a crash is a reported failure, never a traceback
        return "FAIL", "CRASH %s: %s" % (type(e).__name__, e)
    finally:
        restore_modes(T)
        shutil.rmtree(T, ignore_errors=True)


def main():
    counts = {"PASS": 0, "FAIL": 0, "SKIP": 0}
    print("selftest for %s (tool_version %s), %d cases" % (os.path.basename(SCRIPT), hd.TOOL_VERSION, len(CASES)))
    for name, kw in CASES:
        status, msg = run_case(name, **kw)
        counts[status] += 1
        print("%s %s: %s" % (status, name, msg))
    print("RESULT: %d passed, %d failed, %d skipped" % (counts["PASS"], counts["FAIL"], counts["SKIP"]))
    return 0 if counts["FAIL"] == 0 and counts["SKIP"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
