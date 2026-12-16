#!/usr/bin/env python3
"""Write fixture snapshots and cases.json for `ssh_access_audit.py selftest`.

usage: make_fixtures.py OUT_DIR

Every case starts from the same clean snapshot and changes exactly what its name says.
cases.json holds the expected status of all 14 checks, the expected exit code and the
check(s) under test ("focus"). Addresses come from the documentation ranges and are
built from numbers here, so no address literal is stored in the repository.
"""
import json, os, sys, time

T = 1797000000          # snapshot time of every fixture (fixed)
HOURS = 168
CHECKS = ["C%02d" % i for i in range(1, 15)]


def ip4(*p):
    return ".".join(str(x) for x in p)


HOME = ip4(192, 0, 2, 10)          # the operator's usual source
OTHER = ip4(198, 51, 100, 7)       # a second source
SCAN = [ip4(203, 0, 113, n) for n in range(1, 41)]
ANY4, LOOP4 = ip4(0, 0, 0, 0), ip4(127, 0, 0, 1)
K1 = "SHA256:fixtureKeyONE" + "0" * 30
K2 = "SHA256:fixtureKeyTWO" + "0" * 30
K3 = "SHA256:fixtureKeyTHREE" + "0" * 28


def stamp(hours_ago, colon=True):
    s = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(T - hours_ago * 3600))
    return s + ("+00:00" if colon else "+0000")


def jl(hours_ago, msg, ident="sshd", colon=True):
    return "%s validator-host %s[4242]: %s" % (stamp(hours_ago, colon), ident, msg)


def accepted(h, src=HOME, user="ops", key=K1, method="publickey", colon=True):
    tail = ": ED25519 %s" % key if method == "publickey" else ""
    return jl(h, "Accepted %s for %s from %s port 50022 ssh2%s" % (method, user, src, tail), colon=colon)


def invalid(h, src, colon=True):
    return jl(h, "Invalid user admin from %s port 40000" % src, colon=colon)


def preauth(h, src, user="root"):
    return jl(h, "Connection closed by authenticating user %s %s port 40001 [preauth]" % (user, src))


def clean():
    sshd_t = ["port 22", "permitrootlogin no", "pubkeyauthentication yes", "passwordauthentication no",
              "kbdinteractiveauthentication no", "maxauthtries 4", "usepam yes"]
    journal = [accepted(h) for h in (150, 126, 102, 78, 54, 30, 20, 12, 6, 1)]
    journal += [invalid(160 - i * 0.75, SCAN[i % 40]) for i in range(200)]
    journal += [preauth(100 - i, SCAN[i]) for i in range(20)]
    journal += [jl(90, "Connection closed by %s port 40002" % SCAN[3]),
                jl(90, "pam_unix(sshd:session): session opened for user ops(uid=1000) by ops(uid=0)")]
    sudo = [jl(h, "     ops : TTY=pts/0 ; PWD=/home/ops ; USER=root ; COMMAND=/usr/bin/docker ps", "sudo") for h in (126, 78, 30)]
    sudo += [jl(h, "     ops : PWD=/home/ops ; USER=root ; COMMAND=/usr/bin/journalctl -u ssh", "sudo") for h in (20, 6)]
    sudo += [jl(6, "pam_unix(sudo:session): session opened for user root(uid=0) by ops(uid=1000)", "sudo")]
    keys = ["# login-capable accounts checked: 3", "# forced-command lines: ops=0", "ops\t256\t%s\tED25519" % K1]
    listen = ["LISTEN 0 4096 %s:5005 %s:*" % (LOOP4, ANY4), "LISTEN 0 4096 %s:6006 %s:*" % (LOOP4, ANY4),
              "LISTEN 0 4096 %s:22 %s:*" % (ANY4, ANY4), "LISTEN 0 4096 [::]:22 [::]:*",
              "LISTEN 0 4096 %s:2559 %s:*" % (ANY4, ANY4), "LISTEN 0 4096 %s%%lo:53 %s:*" % (ip4(127, 0, 0, 53), ANY4)]
    fw = ["Status: active", "Logging: on (low)", "Default: deny (incoming), allow (outgoing), disabled (routed)",
          "New profiles: skip", "", "To                         Action      From",
          "--                         ------      ----",
          "22/tcp                     ALLOW IN    %s               # SSH from the operator" % HOME,
          "2559/tcp                   ALLOW IN    Anywhere                   # peer protocol",
          "2559/tcp (v6)              ALLOW IN    Anywhere (v6)              # peer protocol"]
    return {"sshd_T.txt": sshd_t, "sshd_journal.txt": journal, "sudo_journal.txt": sudo,
            "authorized_keys.txt": keys, "listen.txt": listen, "firewall.txt": fw,
            "meta": {"tool": "ssh_access_audit", "version": "fixture", "collected_at": T, "window_hours": HOURS,
                     "salt": "fixture-salt", "commands": []}}


CASES = []


def case(name, focus, expect=None, config=None, mutate=None, counts=None):
    snap = clean()
    cfg = {"known_keys": [K1, K2]}
    if mutate:
        mutate(snap)
    if config:
        cfg.update(config)
    exp = {c: "PASS" for c in CHECKS}
    exp.update(expect or {})
    vals = set(exp.values())
    code = 2 if "FAIL" in vals else 1 if vals & {"WARN", "UNKNOWN"} else 0
    meta = {"name": name, "focus": focus, "expect": exp, "exit": code, "config": cfg}
    if counts:
        meta["counts"] = counts
    CASES.append((meta, snap))


def sub(fname, old, new):
    def f(s):
        assert any(old in l for l in s[fname]), (fname, old)
        s[fname] = [l.replace(old, new) for l in s[fname]]
    return f


def drop(fname):
    return lambda s: s.pop(fname)


def add(fname, *lines):
    return lambda s: s[fname].extend(lines)


def both(*fs):
    def f(s):
        for g in fs:
            g(s)
    return f


def set_journal(lines):
    def f(s):
        s["sshd_journal.txt"] = lines
    return f


def without_accepts(s):
    s["sshd_journal.txt"] = [l for l in s["sshd_journal.txt"] if "Accepted" not in l]


def fill_failures(n):
    """Leave exactly n failed attempts in the journal (clean has 220)."""
    def f(s):
        s["sshd_journal.txt"] += [invalid(140 - (i % 130), SCAN[i % 40]) for i in range(n - 220)]
    return f


U = "UNKNOWN"
case("clean", ["C01", "C04", "C12"], counts={"accepted": 10, "accepted_sources": 1, "accepted_keys": 1, "invalid_user": 200,
     "auth_preauth_end": 20, "failed_events": 220, "failed_sources": 40, "sudo_commands": 5, "authorized_keys": 1,
     "public_listen_ports": [22, 2559], "throttle_dropped": 0})
# sshd settings
case("root_login_yes", ["C01"], {"C01": "FAIL"}, mutate=sub("sshd_T.txt", "permitrootlogin no", "permitrootlogin yes"))
case("root_login_key_only", ["C01"], {"C01": "WARN"}, mutate=sub("sshd_T.txt", "permitrootlogin no", "permitrootlogin without-password"))
case("password_login_enabled", ["C02"], {"C02": "FAIL"}, mutate=sub("sshd_T.txt", "passwordauthentication no", "passwordauthentication yes"))
case("kbdinteractive_enabled", ["C02"], {"C02": "WARN"}, mutate=sub("sshd_T.txt", "kbdinteractiveauthentication no", "kbdinteractiveauthentication yes"))
case("maxauthtries_at_limit", ["C03"], mutate=sub("sshd_T.txt", "maxauthtries 4", "maxauthtries 6"))
case("maxauthtries_above_limit", ["C03"], {"C03": "WARN"}, mutate=sub("sshd_T.txt", "maxauthtries 4", "maxauthtries 7"))
case("sshd_settings_missing", ["C01", "C02", "C03"], {"C01": U, "C02": U, "C03": U}, mutate=drop("sshd_T.txt"))
case("permitrootlogin_line_absent", ["C01"], {"C01": U}, mutate=sub("sshd_T.txt", "permitrootlogin no", "x11forwarding no"))
case("kbdinteractive_line_absent", ["C02"], {"C02": U}, mutate=sub("sshd_T.txt", "kbdinteractiveauthentication no", "x11forwarding no"))
case("maxauthtries_line_absent", ["C03"], {"C03": U}, mutate=sub("sshd_T.txt", "maxauthtries 4", "x11forwarding no"))
# accepted logins and keys
case("accepted_password_login", ["C04"], {"C04": "FAIL"}, mutate=add("sshd_journal.txt", accepted(40, method="password")))
case("accepted_kbdinteractive_login", ["C04"], {"C04": "FAIL"}, mutate=add("sshd_journal.txt", accepted(40, method="keyboard-interactive")))
case("accepted_hostbased_login", ["C04"], {"C04": "WARN"}, mutate=add("sshd_journal.txt", accepted(40, method="hostbased")))
case("login_with_removed_key", ["C05", "C06"], {"C05": "WARN"}, mutate=add("sshd_journal.txt", accepted(40, key=K2)))
case("login_logged_without_fingerprint", ["C05"], {"C05": U},
     mutate=add("sshd_journal.txt", jl(40, "Accepted publickey for ops from %s port 50022 ssh2" % HOME)))
case("new_key_fingerprint", ["C06"], {"C06": "FAIL"}, mutate=add("authorized_keys.txt", "ops\t256\t%s\tED25519" % K3))
case("login_with_unknown_key", ["C05", "C06"], {"C06": "FAIL"},
     mutate=both(add("authorized_keys.txt", "ops\t256\t%s\tED25519" % K3), add("sshd_journal.txt", accepted(40, key=K3))))
case("no_known_keys_list", ["C06"], {"C06": U}, config={"known_keys": []})
case("authorized_keys_missing", ["C05", "C06"], {"C05": U, "C06": U}, mutate=drop("authorized_keys.txt"))
case("authorized_keys_none_found", ["C05", "C06"], {"C05": "WARN"},
     mutate=lambda s: s.__setitem__("authorized_keys.txt", ["# login-capable accounts checked: 3"]))
# sources
case("new_source_23h_ago", ["C07"], {"C07": "WARN"}, mutate=add("sshd_journal.txt", accepted(23, src=OTHER)))
case("source_first_seen_25h_ago", ["C07"], mutate=add("sshd_journal.txt", accepted(25, src=OTHER), accepted(2, src=OTHER)))
case("new_source_in_known_range", ["C07"], config={"known_sources": [ip4(198, 51, 100, 0) + "/24"]},
     mutate=add("sshd_journal.txt", accepted(23, src=OTHER)))
case("new_ipv6_source", ["C07"], {"C07": "WARN"}, mutate=add("sshd_journal.txt", accepted(3, src="2001:db8::5")))
case("window_too_short_for_new_source", ["C07"], {"C07": U}, mutate=lambda s: s["meta"].__setitem__("window_hours", 47))
case("window_exactly_twice", ["C07"], mutate=lambda s: s["meta"].__setitem__("window_hours", 48))
# failed attempts
case("fail_rate_at_threshold", ["C08"], {"C08": "WARN"}, config={"fail_rate_warn_per_hour": 2}, mutate=fill_failures(336))
case("fail_rate_just_below", ["C08"], config={"fail_rate_warn_per_hour": 2}, mutate=fill_failures(335))
case("window_length_missing", ["C07", "C08"], {"C07": U, "C08": U}, mutate=lambda s: s["meta"].__setitem__("window_hours", 0))
case("five_failures_before_first_login", ["C09"], {"C09": "WARN"},
     mutate=add("sshd_journal.txt", *[preauth(160 + i, HOME, "ops") for i in range(5)]))
case("four_failures_before_first_login", ["C09"],
     mutate=add("sshd_journal.txt", *[preauth(160 + i, HOME, "ops") for i in range(4)]))
case("failures_only_after_first_login", ["C09"],
     mutate=add("sshd_journal.txt", *[preauth(140 - i, HOME, "ops") for i in range(8)]))
case("invalid_user_then_login_same_source", ["C09"], {"C09": "WARN"},
     mutate=add("sshd_journal.txt", *[invalid(155 + i, HOME) for i in range(5)]))
case("failed_password_valid_user_counted", ["C08", "C09"], {"C09": "WARN"},
     mutate=add("sshd_journal.txt", *[jl(160 + i, "Failed password for ops from %s port 40003 ssh2" % HOME) for i in range(5)]))
case("maxstartups_throttling", ["C10"], {"C10": "WARN"},
     mutate=add("sshd_journal.txt", jl(50, "error: beginning MaxStartups throttling"),
                jl(50, "drop connection #10 from [%s]:40004 on [%s]:22 past MaxStartups" % (SCAN[0], ANY4)),
                jl(49.9, "exited MaxStartups throttling after 00:00:03, 24 connections dropped"),
                jl(49, "error: beginning MaxStartups throttling"),
                jl(48.9, "exited MaxStartups throttling after 00:00:00, 3 connections dropped")),
     counts={"throttle_starts": 2, "throttle_drops": 1, "throttle_dropped": 27})
case("maxstartups_exit_line_only", ["C10"], {"C10": "WARN"},
     mutate=add("sshd_journal.txt", jl(167.9, "exited MaxStartups throttling after 00:00:02, 4 connections dropped")),
     counts={"throttle_starts": 0, "throttle_drops": 0, "throttle_dropped": 4})
case("journal_missing", ["C04", "C05", "C07", "C08", "C09", "C10"],
     {"C04": U, "C05": U, "C07": U, "C08": U, "C09": U, "C10": U}, mutate=drop("sshd_journal.txt"))
case("journal_empty_file", ["C04", "C08"], {"C04": U, "C05": U, "C07": U, "C08": U, "C09": U, "C10": U},
     mutate=set_journal([]))
case("journal_no_entries_marker", ["C04", "C08"], mutate=set_journal(["-- No entries --"]))
case("journal_old_timestamp_format", ["C04", "C07"],
     mutate=set_journal([accepted(h, colon=False) for h in (150, 100, 50, 30)] + [invalid(90, SCAN[1], colon=False)]))
case("no_logins_in_window", ["C04", "C05", "C07"], mutate=without_accepts)
# sudo
case("sudo_user_not_in_sudoers", ["C11"], {"C11": "FAIL"},
     mutate=add("sudo_journal.txt", jl(9, "   guest : user NOT in sudoers ; TTY=pts/1 ; PWD=/home/guest ; USER=root ; COMMAND=/usr/bin/id", "sudo")))
case("sudo_incorrect_password", ["C11"], {"C11": "WARN"},
     mutate=add("sudo_journal.txt", jl(9, "     ops : 3 incorrect password attempts ; TTY=pts/1 ; PWD=/home/ops ; USER=root ; COMMAND=/usr/bin/id", "sudo")))
case("sudo_password_required", ["C11"], {"C11": "WARN"},
     mutate=add("sudo_journal.txt", jl(9, "     ops : a password is required ; PWD=/home/ops ; USER=root ; COMMAND=/usr/bin/id", "sudo")))
case("sudo_journal_missing", ["C11"], {"C11": U}, mutate=drop("sudo_journal.txt"))
case("sudo_no_entries_marker", ["C11"], mutate=lambda s: s.__setitem__("sudo_journal.txt", ["-- No entries --"]))
# listeners
case("admin_port_on_all_addresses", ["C12"], {"C12": "FAIL"}, mutate=sub("listen.txt", "%s:5005" % LOOP4, "%s:5005" % ANY4))
case("admin_port_on_wildcard_star", ["C12"], {"C12": "FAIL"}, mutate=sub("listen.txt", "%s:6006" % LOOP4, "*:6006"))
case("extra_public_port", ["C12"], {"C12": "WARN"}, mutate=add("listen.txt", "LISTEN 0 511 %s:8080 %s:*" % (ANY4, ANY4)))
case("admin_port_on_ipv6_loopback", ["C12"], mutate=add("listen.txt", "LISTEN 0 4096 [::1]:50051 [::]:*"))
case("admin_port_on_private_address", ["C12"], {"C12": "FAIL"}, mutate=add("listen.txt", "LISTEN 0 4096 %s:6005 %s:*" % (ip4(10, 0, 0, 5), ANY4)))
case("listeners_missing", ["C12"], {"C12": U}, mutate=drop("listen.txt"))
case("listeners_unparsable", ["C12"], {"C12": U}, mutate=lambda s: s.__setitem__("listen.txt", ["Netid State Local Peer"]))
# firewall
case("firewall_inactive", ["C13", "C14"], {"C13": "WARN", "C14": U}, mutate=lambda s: s.__setitem__("firewall.txt", ["Status: inactive"]))
case("firewall_missing", ["C13", "C14"], {"C13": U, "C14": U}, mutate=drop("firewall.txt"))
case("firewall_no_status_line", ["C13", "C14"], {"C13": U, "C14": U}, mutate=lambda s: s.__setitem__("firewall.txt", ["ERROR: problem running"]))
case("firewall_admin_port_allowed", ["C13"], {"C13": "FAIL"},
     mutate=add("firewall.txt", "5005/tcp                   ALLOW IN    Anywhere"))
case("firewall_extra_port_allowed", ["C13"], {"C13": "WARN"},
     mutate=add("firewall.txt", "8080/tcp                   ALLOW IN    Anywhere"))
case("firewall_admin_port_from_one_address", ["C13"],
     mutate=add("firewall.txt", "5005/tcp                   ALLOW IN    %s" % HOME))
case("firewall_default_allow", ["C13", "C14"], {"C13": "WARN", "C14": "WARN"},
     mutate=sub("firewall.txt", "Default: deny (incoming)", "Default: allow (incoming)"))
case("ssh_open_to_anywhere", ["C14"], {"C14": "WARN"},
     mutate=sub("firewall.txt", "ALLOW IN    %s      " % HOME, "ALLOW IN    Anywhere        "))
case("ssh_open_to_anywhere_v6_only", ["C14"], {"C14": "WARN"},
     mutate=add("firewall.txt", "22/tcp (v6)                ALLOW IN    Anywhere (v6)              # SSH"))
case("ssh_limit_from_anywhere", ["C14"], {"C14": "WARN"},
     mutate=add("firewall.txt", "22/tcp                     LIMIT IN    Anywhere"))
case("ssh_app_profile_open", ["C14"], {"C14": "WARN"},
     mutate=add("firewall.txt", "OpenSSH                    ALLOW IN    Anywhere"))
case("ssh_denied_from_anywhere", ["C14"],
     mutate=add("firewall.txt", "22/tcp                     DENY IN     Anywhere"))
case("ssh_on_other_port_open", ["C13", "C14"], {"C13": "WARN", "C14": "WARN", "C12": "WARN"},
     mutate=both(sub("sshd_T.txt", "port 22", "port 2222"), add("firewall.txt", "2222/tcp                   ALLOW IN    Anywhere"),
                 add("listen.txt", "LISTEN 0 128 %s:2222 %s:*" % (ANY4, ANY4))))


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    for meta, snap in CASES:
        d = os.path.join(out, meta["name"])
        os.makedirs(d, exist_ok=True)
        for name, lines in snap.items():
            if name == "meta":
                json.dump(lines, open(os.path.join(d, "meta.json"), "w"), indent=1)
            else:
                open(os.path.join(d, name), "w").write("".join(l + "\n" for l in lines))
    json.dump([m for m, _ in CASES], open(os.path.join(out, "cases.json"), "w"), indent=1)
    print("wrote %d fixture snapshots and cases.json to %s" % (len(CASES), out))


if __name__ == "__main__":
    main()
