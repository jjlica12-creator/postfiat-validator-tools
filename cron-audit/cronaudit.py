#!/usr/bin/env python3
"""cronaudit.py - read-only audit of the scheduled jobs inside a container.

collect  reads the schedule and rule files of a running container through
         /proc/PID/root and prints a text snapshot to stdout. It starts nothing
         in the container and writes nothing on the host. The SHA-256 of the
         snapshot goes to stderr.
analyze  works offline on a snapshot: crontab lines, fire times, run-parts
         scripts, logrotate rules, rotated files, and graded checks.

Python standard library only. See NOTE.md for what the checks mean.
"""
import sys
sys.dont_write_bytecode = True
import fnmatch
import hashlib
import os
import re
import time
from urllib.parse import quote, unquote

VERSION = "1"
CRON_DIRS = ["/etc/cron.hourly", "/etc/cron.daily", "/etc/cron.weekly", "/etc/cron.monthly"]
BIN_DIRS = ["/usr/local/sbin", "/usr/local/bin", "/usr/sbin", "/usr/bin", "/sbin", "/bin"]
PACKAGES = ["cron", "cronie", "anacron", "logrotate", "debianutils", "systemd-cron"]
DEFAULT_STATE = "/var/lib/logrotate/status"
MAXFILE = 65536
ABS_RE = re.compile(r"(?<![\w.$}/-])/(?:[\w.+-]+/)*[\w.+-]+")
SHELL_WORDS = {"if", "then", "else", "elif", "fi", "for", "while", "do", "done", "case", "esac",
               "exit", "return", "set", "cd", "test", "[", "{", "}", "exec", "eval", "echo", ":",
               "true", "false", "command", "export", "local", "sleep", "!", "in", "function"}
REDACT = [
    (re.compile(r"\b[nsr][1-9A-HJ-NP-Za-km-z]{25,}\b"), "<redacted-key>"),
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b"), "<redacted-ip>"),
    (re.compile(r"(?i)\b(password|passwd|secret|token|api_?key)(\s*[=:]\s*)\S+"), r"\1\2<redacted>"),
]


# ----------------------------------------------------------------- shared
def strip_comment(line):
    s = line.strip()
    return "" if s.startswith("#") else s


def command_words(cmd):
    """First word of every simple command in a shell line (rough, by design)."""
    out = []
    for seg in re.split(r"\|\||&&|[;|{}()]", cmd):
        toks = seg.split()
        while toks and (toks[0] in SHELL_WORDS or re.match(r"^\w+=", toks[0])):
            if toks[0] in ("test", "[", "echo", "exit", "cd", "set", "sleep", "return", "export", "local", "eval"):
                toks = []
                break
            toks = toks[1:]
        if toks and re.match(r"^[\w./+-]+$", toks[0]):
            out.append(toks[0])
    return out


def is_crontab_env(line):
    return re.match(r"^\s*[A-Za-z_]\w*\s*=", line) is not None


def split_crontab_line(line, system):
    """Return (schedule, user, command) or raise ValueError."""
    s = line.strip()
    if s.startswith("@"):
        parts = s.split(None, 2 if system else 1)
        need = 3 if system else 2
        if len(parts) < need:
            raise ValueError("too few fields")
        return (parts[0], parts[1], parts[2]) if system else (parts[0], None, parts[1])
    parts = s.split(None, 6 if system else 5)
    need = 7 if system else 6
    if len(parts) < need:
        raise ValueError("too few fields")
    sched = " ".join(parts[:5])
    return (sched, parts[5], parts[6]) if system else (sched, None, parts[5])


# ---------------------------------------------------------------- collect
class Root:
    """Read-only view of a directory tree used as a file system root."""

    def __init__(self, root):
        self.root = root.rstrip("/")

    def resolve(self, path, hops=0):
        """Follow symlinks inside the root; return the real host path."""
        cur = ""
        parts = [p for p in path.split("/") if p]
        i = 0
        while i < len(parts):
            p = parts[i]
            i += 1
            if p == ".":
                continue
            if p == "..":
                cur = cur.rsplit("/", 1)[0] if cur else ""
                continue
            cand = cur + "/" + p
            host = self.root + cand
            if os.path.islink(host):
                hops += 1
                if hops > 40:
                    raise OSError("too many links")
                tgt = os.readlink(host)
                rest = parts[i:]
                if tgt.startswith("/"):
                    cur = ""
                parts = [q for q in tgt.split("/") if q] + rest
                i = 0
                continue
            cur = cand
        return self.root + (cur or "/")

    def stat_line(self, path):
        try:
            host = self.resolve(path)
            st = os.stat(host)
        except OSError:
            return "X %s - 0 0 0 0" % quote(path)
        kind = "d" if os.path.isdir(host) else "f" if os.path.isfile(host) else "o"
        if os.path.islink(self.root + path):
            kind = kind.upper()
        return "X %s %s %04o %d %d %d" % (quote(path), kind, st.st_mode & 0o7777, st.st_uid,
                                          st.st_size, int(st.st_mtime))

    def read(self, path):
        try:
            host = self.resolve(path)
            if not os.path.isfile(host) or os.path.getsize(host) > MAXFILE:
                return None
            with open(host, "r", errors="replace") as f:
                return f.read().split("\n")
        except OSError:
            return None

    def listdir(self, path):
        try:
            return sorted(os.listdir(self.resolve(path)))
        except OSError:
            return None


def redact(line, counter):
    for rx, rep in REDACT:
        line, n = rx.subn(rep, line)
        counter[0] += n
    return line


def logrotate_refs(lines):
    """Log patterns, include targets and state files named in logrotate text."""
    pats, incs = [], []
    depth = 0
    in_script = False
    for raw in lines:
        s = strip_comment(raw)
        if not s:
            continue
        if in_script:
            if s == "endscript":
                in_script = False
            continue
        if depth and s.split()[0] in ("postrotate", "prerotate", "firstaction", "lastaction", "preremove"):
            in_script = True
            continue
        if depth == 0 and s.split()[0] == "include" and len(s.split()) > 1:
            incs.append(s.split()[1])
            continue
        if depth == 0 and (s.startswith("/") or s.startswith('"/')):
            for t in s.replace("{", " ").split():
                pats.append(t.strip('"'))
        if "{" in s:
            depth += 1
        if "}" in s:
            depth = max(0, depth - 1)
    return pats, incs


def collect(argv, out=None, err=None, now=None):
    out = out or sys.stdout
    err = err or sys.stderr
    pid = root = None
    extra = []
    i = 0
    while i < len(argv):
        if argv[i] == "--pid":
            pid = argv[i + 1]
            i += 2
        elif argv[i] == "--root":
            root = argv[i + 1]
            i += 2
        elif argv[i] == "--extra":
            extra.append(argv[i + 1])
            i += 2
        else:
            raise SystemExit("collect: unknown argument " + argv[i])
    if root is None:
        if pid is None:
            raise SystemExit("collect: give --pid PID or --root DIR")
        root = "/proc/%s/root" % pid
    R = Root(root)
    L = []
    cnt = [0]
    t = int(now if now is not None else time.time())
    L.append("#cronaudit-snapshot v" + VERSION)
    L.append("T %d %s" % (t, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))))

    done_files = set()
    texts = {}

    def emit_file(path):
        if path in done_files:
            return
        done_files.add(path)
        lines = R.read(path)
        if lines is None:
            return
        if lines and lines[-1] == "":
            lines = lines[:-1]
        texts[path] = lines
        L.append("F %s %d" % (quote(path), len(lines)))
        for ln in lines:
            L.append("| " + redact(ln, cnt))

    def emit_dir(path, with_files):
        names = R.listdir(path)
        if names is None:
            L.append("D %s -" % quote(path))
            return []
        L.append("D %s %d" % (quote(path), len(names)))
        for n in names:
            L.append(R.stat_line(path + "/" + n))
        L.append("E")
        if with_files:
            for n in names:
                emit_file(path + "/" + n)
        return names

    # time zone
    try:
        L.append("Z localtime " + quote(os.readlink(R.root + "/etc/localtime")))
    except OSError:
        L.append("Z localtime -")
    tz = R.read("/etc/timezone")
    L.append("Z timezone " + (quote(tz[0].strip()) if tz and tz[0].strip() else "-"))

    # packages
    st = None
    try:
        with open(R.resolve("/var/lib/dpkg/status"), "r", errors="replace") as f:
            st = f.read()
    except OSError:
        pass
    if st is None:
        L.append("P - -")
    else:
        for block in st.split("\n\n"):
            m = re.search(r"^Package: (\S+)$", block, re.M)
            v = re.search(r"^Version: (\S+)$", block, re.M)
            s = re.search(r"^Status: (.*)$", block, re.M)
            if m and v and m.group(1) in PACKAGES and s and "installed" in s.group(1).split()[-1:]:
                L.append("P %s %s" % (m.group(1), v.group(1)))

    # crontabs and run-parts directories
    L.append(R.stat_line("/etc/crontab"))
    emit_file("/etc/crontab")
    emit_dir("/etc/cron.d", True)
    emit_dir("/var/spool/cron/crontabs", True)
    for d in CRON_DIRS:
        emit_dir(d, True)

    # logrotate rules
    L.append(R.stat_line("/etc/logrotate.conf"))
    emit_file("/etc/logrotate.conf")
    emit_dir("/etc/logrotate.d", True)
    for p in extra:
        L.append(R.stat_line(p))
        emit_file(p)

    # what the job files refer to
    probes = {"/run/systemd/system", "/usr/sbin/anacron", "/usr/sbin/cron", "/usr/sbin/crond",
              "/usr/sbin/logrotate", DEFAULT_STATE}
    names = set()
    states = {DEFAULT_STATE}
    logdirs = set()
    for path in sorted(texts):
        lines = texts[path]
        is_lr = path == "/etc/logrotate.conf" or path.startswith("/etc/logrotate.d/")
        if is_lr:
            pats, incs = logrotate_refs(lines)
            for p in pats:
                logdirs.add(os.path.dirname(re.split(r"[*?\[]", p)[0]))
            continue
        system = path == "/etc/crontab" or path.startswith("/etc/cron.d/")
        spool = path.startswith("/var/spool/cron/")
        for raw in lines:
            s = strip_comment(raw)
            if not s:
                continue
            cmd = s
            if system or spool:
                if is_crontab_env(s):
                    continue
                try:
                    cmd = split_crontab_line(s, system)[2]
                except ValueError:
                    continue
            for m in ABS_RE.findall(cmd):
                probes.add(m)
            if system or spool:
                for w in command_words(cmd):
                    if not w.startswith("/"):
                        names.add(w)
            m = re.search(r"logrotate\b.*?(?:-s|--state)[ =](\S+)", cmd)
            if m:
                states.add(m.group(1))
    for p in sorted(probes):
        L.append(R.stat_line(p))
    for n in sorted(names):
        found = "-"
        for d in BIN_DIRS:
            try:
                host = R.resolve(d + "/" + n)
            except OSError:
                continue
            if os.path.isfile(host) and os.access(host, os.X_OK):
                found = d + "/" + n
                break
        L.append("B %s %s" % (quote(n), found))
    for s in sorted(states):
        emit_file(s)
    for d in sorted(x for x in logdirs if x and x != "/"):
        emit_dir(d, False)

    # processes of the container's cgroup
    procs = None
    if pid is not None:
        try:
            with open("/proc/%s/cgroup" % pid) as f:
                cg = [l.strip() for l in f if l.startswith("0::")]
            with open("/sys/fs/cgroup" + cg[0][3:] + "/cgroup.procs") as f:
                pids = f.read().split()
            with open("/proc/stat") as f:
                btime = int(re.search(r"^btime (\d+)", f.read(), re.M).group(1))
            tck = os.sysconf("SC_CLK_TCK")
            procs = []
            for q in pids:
                try:
                    with open("/proc/%s/stat" % q) as f:
                        sline = f.read()
                except OSError:
                    continue
                comm = sline[sline.index("(") + 1:sline.rindex(")")]
                rest = sline[sline.rindex(")") + 2:].split()
                procs.append("C %s %s %d %s" % (q, rest[1], btime + int(rest[19]) // tck, quote(comm)))
        except (OSError, IndexError, AttributeError, ValueError):
            procs = None
    if procs is None:
        L.append("C - - - -")
    else:
        L.extend(procs)
    L.append("R %d" % cnt[0])
    L.append("#end")
    data = ("\n".join(L) + "\n").encode()
    if hasattr(out, "buffer"):
        out.buffer.write(data)
        out.flush()
    else:
        out.write(data.decode())
    err.write("host_sha256 %s bytes=%d\n" % (hashlib.sha256(data).hexdigest(), len(data)))
    return 0


# ---------------------------------------------------------------- analyze
class Snap:
    def __init__(self, text):
        self.t = None
        self.tz_link = None
        self.tz_name = None
        self.tz_seen = False
        self.pkgs = {}
        self.pkgs_seen = False
        self.stat = {}
        self.files = {}
        self.dirs = {}
        self.bins = {}
        self.procs = None
        self.redactions = None
        self.complete = False
        lines = text.split("\n")
        i = 0
        curdir = None
        while i < len(lines):
            ln = lines[i]
            i += 1
            if not ln:
                continue
            tag = ln[0]
            f = ln.split(" ")
            if ln.startswith("#end"):
                self.complete = True
            elif ln == "E":
                curdir = None
            elif tag == "T" and len(f) >= 2:
                self.t = int(f[1])
            elif tag == "Z" and len(f) >= 3:
                self.tz_seen = True
                v = None if f[2] == "-" else unquote(f[2])
                if f[1] == "localtime":
                    self.tz_link = v
                else:
                    self.tz_name = v
            elif tag == "P" and len(f) >= 3:
                self.pkgs_seen = True
                if f[1] != "-":
                    self.pkgs[f[1]] = f[2]
            elif tag == "X" and len(f) >= 7:
                p = unquote(f[1])
                self.stat[p] = {"kind": f[2], "mode": int(f[3], 8), "uid": int(f[4]),
                                "size": int(f[5]), "mtime": int(f[6])}
                if curdir and os.path.dirname(p) == curdir:
                    self.dirs[curdir].append(os.path.basename(p))
            elif tag == "D" and len(f) >= 3:
                p = unquote(f[1])
                if f[2] == "-":
                    curdir = None
                else:
                    self.dirs[p] = []
                    curdir = p
            elif tag == "F" and len(f) >= 3:
                n = int(f[2])
                body = []
                for k in range(n):
                    b = lines[i + k] if i + k < len(lines) else "|?"
                    body.append(b[2:] if b.startswith("| ") else ("" if b == "|" else None))
                i += n
                self.files[unquote(f[1])] = body
                curdir = None
            elif tag == "B" and len(f) >= 3:
                self.bins[unquote(f[1])] = None if f[2] == "-" else f[2]
                curdir = None
            elif tag == "C" and len(f) >= 5:
                curdir = None
                if self.procs is None:
                    self.procs = []
                if f[1] != "-":
                    self.procs.append({"pid": f[1], "ppid": f[2], "start": int(f[3]), "comm": unquote(f[4])})
                else:
                    self.procs = None
            elif tag == "R" and len(f) >= 2:
                self.redactions = int(f[1])

    def exists(self, path, flag="e"):
        """True/False, or None when the snapshot holds no probe for the path."""
        st = self.stat.get(path)
        if st is None:
            return None
        if st["kind"] == "-":
            return False
        k = st["kind"].lower()
        if flag == "d":
            return k == "d"
        if flag == "f":
            return k == "f"
        if flag == "x":
            return bool(st["mode"] & 0o111)
        return True


MONTHS = dict((m, i + 1) for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split()))
DOWS = dict((d, i) for i, d in enumerate("sun mon tue wed thu fri sat".split()))
NICK = {"@hourly": "0 * * * *", "@daily": "0 0 * * *", "@midnight": "0 0 * * *", "@weekly": "0 0 * * 0",
        "@monthly": "0 0 1 * *", "@yearly": "0 0 1 1 *", "@annually": "0 0 1 1 *"}


def parse_field(text, lo, hi, names=None):
    vals = set()
    for part in text.split(","):
        step = 1
        if "/" in part:
            part, s = part.split("/", 1)
            step = int(s)
            if step < 1:
                raise ValueError("bad step")
        if part == "*":
            a, b = lo, hi
        elif "-" in part:
            x, y = part.split("-", 1)
            a, b = conv(x, names), conv(y, names)
        else:
            a = b = conv(part, names)
        if a < lo or b > hi or a > b:
            raise ValueError("out of range: " + text)
        vals.update(range(a, b + 1, step))
    return vals


def conv(x, names):
    if names and x.lower() in names:
        return names[x.lower()]
    if not x.isdigit():
        raise ValueError("bad value: " + x)
    return int(x)


class Schedule:
    def __init__(self, text):
        self.text = text
        self.reboot = text == "@reboot"
        if self.reboot:
            return
        t = NICK.get(text, text)
        if t.startswith("@"):
            raise ValueError("unknown nickname " + text)
        f = t.split()
        if len(f) != 5:
            raise ValueError("need five fields")
        self.minute = parse_field(f[0], 0, 59)
        self.hour = parse_field(f[1], 0, 23)
        self.dom = parse_field(f[2], 1, 31)
        self.month = parse_field(f[3], 1, 12, MONTHS)
        dow = parse_field(f[4], 0, 7, DOWS)
        self.dow = set(d % 7 for d in dow)
        self.dom_star = f[2].startswith("*")
        self.dow_star = f[4].startswith("*")

    def match(self, tm):
        if self.reboot:
            return False
        if tm.tm_min not in self.minute or tm.tm_hour not in self.hour or tm.tm_mon not in self.month:
            return False
        d1 = tm.tm_mday in self.dom
        d2 = (tm.tm_wday + 1) % 7 in self.dow
        if self.dom_star or self.dow_star:
            return d1 and d2
        return d1 or d2

    def fires(self, start, minutes, limit=None):
        """Epoch seconds of fire minutes in (start, start + minutes*60]; at most 'limit' of them."""
        out = []
        base = start - start % 60
        for k in range(1, minutes + 1):
            e = base + 60 * k
            if self.match(time.gmtime(e)):
                out.append(e)
                if limit is not None and len(out) >= limit:
                    break
        return out


CRON_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")
DANGER = [
    ("signal", re.compile(r"\b(kill|pkill|killall)\b")),
    ("service", re.compile(r"\b(systemctl|service|supervisorctl)\b.*\b(restart|stop|kill|reload)\b")),
    ("power", re.compile(r"\b(reboot|shutdown|halt|poweroff)\b")),
    ("docker", re.compile(r"\bdocker\b.*\b(restart|stop|kill|rm)\b")),
    ("nodestop", re.compile(r"\b(postfiatd|rippled|xrpld)\b.*\bstop\b")),
]
NODE_RE = re.compile(r"\b(postfiatd|rippled|xrpld)\b|\bkill\b.*\s1\b")
TABOO = (",v", ".bak", ".cfsaved", ".disabled", ".dpkg-bak", ".dpkg-del", ".dpkg-dist", ".dpkg-new", ".dpkg-old",
         ".dpkg-tmp", ".rhn-cfg-tmp-*", ".rpmnew", ".rpmorig", ".rpmsave", ".swp", ".ucf-dist", ".ucf-new", ".ucf-old", "~")
SIZE_RE = re.compile(r"^(\d+)([kMG]?)$")


def parse_size(v):
    m = SIZE_RE.match(v)
    if not m:
        return None
    return int(m.group(1)) * {"": 1, "k": 1024, "M": 1024 ** 2, "G": 1024 ** 3}[m.group(2)]


FREQ = ("hourly", "daily", "weekly", "monthly", "yearly")


def set_opt(opts, w):
    """Store one directive; a later frequency or a 'no...' form replaces the earlier one."""
    if w[0] in FREQ:
        for k in FREQ:
            opts.pop(k, None)
    if w[0].startswith("no") and w[0][2:] in opts:
        del opts[w[0][2:]]
        return
    opts[w[0]] = " ".join(w[1:])


def parse_logrotate(snap, path, defaults, rules, missing, seen):
    """Parse one config file (or every file of a directory) into rules."""
    if path in snap.dirs:
        for n in snap.dirs[path]:
            if n.startswith(".") or any(fnmatch.fnmatch(n, "*" + t) for t in TABOO):
                continue
            st = snap.stat.get(path + "/" + n)
            if st and st["kind"].lower() == "f":
                parse_logrotate(snap, path + "/" + n, defaults, rules, missing, seen)
        return
    if path in seen:
        return
    seen.add(path)
    lines = snap.files.get(path)
    if lines is None:
        missing.append(path)
        return
    cur = None
    script = None
    for raw in lines:
        if raw is None:
            continue
        s = strip_comment(raw)
        if script is not None:
            if s == "endscript":
                script = None
            elif s:
                cur["scripts"][script].append(s)
            continue
        if not s:
            continue
        w = s.split()
        if cur is None:
            if s.startswith("/") or s.startswith('"/') or "{" in s:
                pats = [x.strip('"') for x in s.replace("{", " ").split()]
                cur = {"file": path, "patterns": pats, "opts": dict(defaults), "scripts": {}, "open": "{" in s}
                continue
            if w[0] == "include" and len(w) > 1:
                parse_logrotate(snap, w[1], defaults, rules, missing, seen)
            else:
                set_opt(defaults, w)
            continue
        if not cur["open"]:
            if "{" in s:
                cur["open"] = True
            else:
                cur["patterns"] += [x.strip('"') for x in w]
            continue
        if s == "}":
            rules.append(cur)
            cur = None
            continue
        if w[0] in ("postrotate", "prerotate", "firstaction", "lastaction", "preremove"):
            script = w[0]
            cur["scripts"][script] = []
            continue
        set_opt(cur["opts"], w)


def find_invocations(text):
    """logrotate command lines in a shell text: list of (state, configs, force)."""
    out = []
    for seg in re.split(r"\|\||&&|;", text):
        toks = seg.split()
        for k, tk in enumerate(toks):
            if os.path.basename(tk) == "logrotate" and (k == 0 or toks[k - 1] in ("exec", "then", "else", "do", "{")):
                args = toks[k + 1:]
                state = DEFAULT_STATE
                cfgs = []
                force = False
                j = 0
                while j < len(args):
                    a = args[j]
                    if a in ("-s", "--state") and j + 1 < len(args):
                        state = args[j + 1]
                        j += 2
                        continue
                    if a.startswith("--state="):
                        state = a[8:]
                    elif a in ("-f", "--force"):
                        force = True
                    elif a.startswith("-") or a.startswith(">") or a.startswith("2>"):
                        pass
                    elif a.startswith("/"):
                        cfgs.append(a)
                    j += 1
                if cfgs:
                    out.append((state, cfgs, force))
                break
    return out


def fmt_t(e):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(e))


def dateformat_regex(fmt):
    rx = ""
    i = 0
    order = []
    while i < len(fmt):
        c = fmt[i]
        if c == "%" and i + 1 < len(fmt):
            d = fmt[i + 1]
            i += 2
            width = {"Y": 4, "m": 2, "d": 2, "H": 2, "M": 2, "S": 2}.get(d)
            if d == "s":
                rx += r"(\d+)"
            elif width:
                rx += r"(\d{%d})" % width
            else:
                return None, None
            order.append(d)
            continue
        rx += re.escape(c)
        i += 1
    return rx, order


def timegm(y, mo, d, h, mi, s):
    days = 0
    for yy in range(1970, y):
        days += 366 if (yy % 4 == 0 and (yy % 100 != 0 or yy % 400 == 0)) else 365
    ml = [31, 29 if (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    days += sum(ml[:mo - 1]) + d - 1
    return days * 86400 + h * 3600 + mi * 60 + s


def analyze(text, node_log="/var/log/postfiatd/debug.log", horizon_days=7):
    S = Snap(text)
    out = []
    checks = []
    w = out.append

    def check(name, verdict, why):
        checks.append((name, verdict, why))

    w("cronaudit analyze v" + VERSION)
    if S.t is None:
        w("snapshot: no time line (T); nothing can be graded")
    else:
        w("snapshot time: %s  complete: %s" % (fmt_t(S.t), "yes" if S.complete else "NO (no #end line)"))
    w("packages: " + (", ".join("%s %s" % (k, S.pkgs[k]) for k in sorted(S.pkgs)) if S.pkgs else
                      ("none of the watched packages" if S.pkgs_seen else "not in snapshot")))

    # ---- time zone
    utc = None
    names = [x for x in (S.tz_link, S.tz_name) if x]
    if names:
        utc = all(re.search(r"(^|/)(UTC|UCT|Zulu|Universal|Etc/UTC)$", n) is not None for n in names)
    w("time zone: localtime -> %s, /etc/timezone %s" % (S.tz_link or "-", S.tz_name or "-"))
    if utc is None:
        check("timezone", "UNKNOWN", "no /etc/localtime link and no /etc/timezone in the snapshot")
    elif utc:
        check("timezone", "OK", "container clock setting is UTC; fire times below are UTC")
    else:
        check("timezone", "WARN", "container time zone is not UTC; cron fires in local time, times below are not UTC")

    # ---- daemon
    if S.procs is None:
        check("cron-running", "UNKNOWN", "no process list of the container in the snapshot")
        w("processes: not in snapshot")
    else:
        crons = [p for p in S.procs if p["comm"] in ("cron", "crond")]
        w("processes in the container's cgroup: " + ", ".join(
            "%s (pid %s, parent %s, started %s)" % (p["comm"], p["pid"], p["ppid"], fmt_t(p["start"])) for p in S.procs))
        if crons:
            check("cron-running", "OK", "%d cron daemon process(es) in the container" % len(crons))
        else:
            check("cron-running", "FAIL", "job files exist but no cron daemon runs in the container; nothing fires")

    # ---- crontabs
    jobs = []
    errors = []
    ignored = []
    tabs = []
    if "/etc/crontab" in S.files:
        tabs.append(("/etc/crontab", True, None))
    for n in S.dirs.get("/etc/cron.d", []):
        p = "/etc/cron.d/" + n
        st = S.stat.get(p, {})
        reason = None
        if not CRON_NAME_RE.match(n):
            reason = "name has characters other than letters, digits, _ and -"
        elif st.get("uid", 0) != 0:
            reason = "not owned by root"
        elif st.get("mode", 0) & 0o022:
            reason = "writable by group or other"
        if reason:
            body = S.files.get(p) or []
            njobs = sum(1 for l in body if l and strip_comment(l) and not is_crontab_env(l))
            ignored.append((p, reason, njobs))
        elif p in S.files:
            tabs.append((p, True, None))
    for n in S.dirs.get("/var/spool/cron/crontabs", []):
        p = "/var/spool/cron/crontabs/" + n
        if p in S.files:
            tabs.append((p, False, n))
    for path, system, owner in tabs:
        env = {}
        for no, raw in enumerate(S.files[path], 1):
            if raw is None:
                errors.append("%s:%d line unreadable in snapshot" % (path, no))
                continue
            s = strip_comment(raw)
            if not s:
                continue
            if is_crontab_env(s):
                k, v = s.split("=", 1)
                env[k.strip()] = v.strip()
                continue
            try:
                sched, user, cmd = split_crontab_line(s, system)
                sc = Schedule(sched)
            except ValueError as e:
                errors.append("%s:%d %s" % (path, no, e))
                continue
            jobs.append({"id": "J%d" % (len(jobs) + 1), "src": "%s:%d" % (path, no), "sched": sc,
                         "user": user or owner, "cmd": cmd, "env": dict(env)})
    w("")
    w("crontab files read by cron: " + (", ".join(t[0] for t in tabs) if tabs else "none"))
    for p, reason, njobs in ignored:
        w("  ignored by cron: %s (%s; %d job line(s) inside)" % (p, reason, njobs))
    if not tabs and "/etc/crontab" not in S.stat and "/etc/cron.d" not in S.dirs:
        check("crontab-parse", "UNKNOWN", "no crontab file in the snapshot")
    elif errors:
        check("crontab-parse", "FAIL", "%d line(s) cron cannot use: %s" % (len(errors), "; ".join(errors)))
    else:
        check("crontab-parse", "OK", "%d job line(s) in %d file(s), all parse" % (len(jobs), len(tabs)))
    bad_ign = [x for x in ignored if x[2] > 0]
    if "/etc/cron.d" not in S.dirs:
        check("crond-ignored-files", "UNKNOWN", "no /etc/cron.d listing in the snapshot")
    elif bad_ign:
        check("crond-ignored-files", "WARN", "job lines in files cron does not read: " +
              ", ".join("%s (%s)" % (x[0], x[1]) for x in bad_ign))
    else:
        check("crond-ignored-files", "OK", "no job line sits in a file cron skips")

    # ---- per job: guards, run-parts, commands, logrotate
    horizon = horizon_days * 1440
    unknown_probe = []
    unknown_guard = []
    missing_cmd = []
    dead = []
    danger = []
    unread_scripts = []
    unlisted = []
    invocations = []
    fire_map = {}

    def probe(path, flag, where):
        r = S.exists(path, flag)
        if r is None:
            unknown_guard.append("%s (%s)" % (path, where))
        return r

    def scan_danger(label, lines):
        for ln in lines:
            for kind, rx in DANGER:
                if rx.search(ln):
                    danger.append((label, kind, bool(NODE_RE.search(ln)), ln.strip()))

    def check_cmds(label, cmdtext):
        for cw in command_words(cmdtext):
            if cw.startswith("/"):
                e = S.exists(cw, "x")
                if e is None:
                    unknown_probe.append("%s (%s)" % (cw, label))
                elif e is False:
                    missing_cmd.append("%s (%s)" % (cw, label))
            elif cw in S.bins:
                if S.bins[cw] is None:
                    missing_cmd.append("%s (%s)" % (cw, label))
            else:
                unknown_probe.append("%s (%s)" % (cw, label))

    w("")
    w("jobs:")
    for j in jobs:
        sc = j["sched"]
        fires = [] if S.t is None else sc.fires(S.t, horizon)
        j["fires"] = fires
        day = [f for f in fires if f <= (S.t or 0) + 86400]
        w("%s  %s  schedule '%s'  user %s" % (j["id"], j["src"], sc.text, j["user"]))
        w("    command: " + j["cmd"])
        if sc.reboot:
            w("    fires: once when the cron daemon starts")
        else:
            nxt = fires[:3]
            if not nxt and S.t is not None:
                nxt = sc.fires(S.t, 400 * 1440, 1)
            w("    fires: %d in the next 24 h, %d in the next %d days; next: %s" % (
                len(day), len(fires), horizon_days, ", ".join(fmt_t(f) for f in nxt) or "none within 400 days"))
        body = j["cmd"]
        active = True
        m = re.match(r"^\s*(?:test\s+-([exdf])\s+(\S+)|\[\s+-([exdf])\s+(\S+)\s+\])\s*\|\|\s*(.*)$", body)
        if m:
            flag, gpath = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
            r = probe(gpath, flag, j["id"] + " guard")
            body = m.group(5)
            if r is True:
                active = False
                w("    guard: %s exists, so the rest of the line never runs" % gpath)
                dead.append("%s (%s is present)" % (j["id"], gpath))
            elif r is False:
                w("    guard: %s is absent, so the rest of the line runs" % gpath)
            else:
                active = None
                w("    guard: %s not probed in the snapshot" % gpath)
        j["active"] = active
        if active is False:
            continue
        scan_danger(j["id"], [body])
        rp = re.search(r"\brun-parts\b((?:\s+-\S+)*)\s+(/\S+)", body)
        scripts = []
        if rp:
            d = rp.group(2).rstrip(";}")
            if d not in S.dirs:
                unlisted.append(d)
                unknown_probe.append("%s listing (%s)" % (d, j["id"]))
                w("    run-parts %s: directory listing not in snapshot" % d)
            else:
                for n in S.dirs[d]:
                    p = d + "/" + n
                    st = S.stat.get(p, {})
                    if not CRON_NAME_RE.match(n):
                        w("    run-parts skips %s (name)" % p)
                    elif st.get("kind", "-").lower() != "f":
                        w("    run-parts skips %s (not a regular file)" % p)
                    elif not st.get("mode", 0) & 0o111:
                        w("    run-parts skips %s (not executable)" % p)
                    else:
                        scripts.append(p)
                if not scripts:
                    w("    run-parts %s: no script would run" % d)
            check_cmds(j["id"], re.sub(r"\brun-parts\b.*", "run-parts", body))
        else:
            check_cmds(j["id"], body)
        texts = [(j["id"], body)]
        for p in scripts:
            lines = S.files.get(p)
            if lines is None:
                unread_scripts.append(p)
                w("    runs %s (content not in snapshot)" % p)
                continue
            code = [strip_comment(l) for l in lines if l is not None]
            code = [c for c in code if c]
            noop = None
            for k, c in enumerate(code):
                g = re.match(r"^if\s+\[\s+(!\s+)?-([exdf])\s+(\S+)\s+\]\s*;\s*then$", c)
                if g and k + 1 < len(code) and code[k + 1] == "exit 0":
                    r = probe(g.group(3), g.group(2), p + " guard")
                    if r is None:
                        noop = noop or "unknown"
                    elif (r is True) != bool(g.group(1)):
                        noop = "exits at once: guard on %s" % g.group(3)
                        break
            if noop and noop != "unknown":
                w("    runs %s  -> %s" % (p, noop))
                dead.append("%s (%s)" % (p, noop))
                continue
            w("    runs %s" % p)
            scan_danger(p, code)
            for c in code:
                if re.match(r"^(exec\s+)?/\S+", c):
                    check_cmds(p, c)
            texts.append((p, "\n".join(code).replace("\n", " ; ")))
        if active is not False:
            for label, tx in texts:
                for state, cfgs, force in find_invocations(tx):
                    invocations.append({"job": j, "via": label, "state": state, "configs": cfgs, "force": force})
            if active:
                for f in fires:
                    fire_map.setdefault(f, []).append(j["id"])
    if not jobs:
        w("  none")

    if missing_cmd:
        check("commands-exist", "FAIL", "command not found in the image: " + ", ".join(sorted(set(missing_cmd))))
    elif unknown_probe or unread_scripts:
        check("commands-exist", "UNKNOWN", "not probed in the snapshot: " +
              ", ".join(sorted(set(unknown_probe + unread_scripts))))
    elif not jobs:
        check("commands-exist", "UNKNOWN", "no job to check")
    else:
        check("commands-exist", "OK", "every command the jobs name exists and is executable")

    # ---- logrotate rules per invocation
    w("")
    w("logrotate invocations:")
    lr_missing = []
    for k, inv in enumerate(invocations, 1):
        inv["id"] = "L%d" % k
        rules = []
        miss = []
        defaults = {}
        seen = set()
        for c in inv["configs"]:
            parse_logrotate(S, c, defaults, rules, miss, seen)
        inv["rules"] = rules
        lr_missing += miss
        w("%s  by %s (%s, schedule '%s')  config %s  state %s%s" % (
            inv["id"], inv["job"]["id"], inv["via"], inv["job"]["sched"].text, " ".join(inv["configs"]),
            inv["state"], "  forced" if inv["force"] else ""))
        for r in rules:
            o = r["opts"]
            crit = "size " + o["size"] if "size" in o else next((x for x in FREQ if x in o), "no criterion")
            w("    %s  [%s]  %s, rotate %s%s%s%s" % (
                " ".join(r["patterns"]), r["file"], crit, o.get("rotate", "0 (default)"),
                ", copytruncate" if "copytruncate" in o else "",
                ", compress" + (" (delayed)" if "delaycompress" in o else "") if "compress" in o else "",
                "".join(", %s script (%d line(s))" % (n, len(v)) for n, v in sorted(r["scripts"].items()))))
            for n, v in r["scripts"].items():
                scan_danger("%s %s %s" % (inv["id"], r["file"], n), v)
    if not invocations:
        w("  none found in the jobs")

    covering = []
    for inv in invocations:
        for r in inv["rules"]:
            if any(fnmatch.fnmatch(node_log, p) for p in r["patterns"]):
                covering.append((inv, r))
    have_lr = "/etc/logrotate.conf" in S.files or "/etc/logrotate.d" in S.dirs
    # node impact
    node_hits = [d for d in danger if d[2]]
    if unread_scripts or unlisted:
        check("node-impact", "UNKNOWN", "script content or directory listing missing for: " + ", ".join(unread_scripts + unlisted))
    elif node_hits:
        check("node-impact", "FAIL", "a job signals, stops or restarts the node: " +
              "; ".join("%s: %s" % (d[0], d[3]) for d in node_hits))
    elif danger:
        check("node-impact", "WARN", "a job signals or restarts something (node not named): " +
              "; ".join("%s: %s" % (d[0], d[3]) for d in danger))
    elif not jobs:
        check("node-impact", "UNKNOWN", "no job to check")
    else:
        check("node-impact", "OK", "no job line, script or logrotate script signals, stops or restarts a process")

    # reopen
    w("")
    w("node log: " + node_log)
    if not have_lr or lr_missing:
        check("node-log-reopen", "UNKNOWN", "logrotate rule files missing from the snapshot" +
              (": " + ", ".join(lr_missing) if lr_missing else ""))
    elif not covering:
        check("node-log-reopen", "WARN", "no scheduled logrotate run covers the node log; it grows without limit")
    else:
        bad = []
        how = set()
        for inv, r in covering:
            post = " ".join(r["scripts"].get("postrotate", []))
            if "copytruncate" in r["opts"]:
                how.add("copytruncate (copy, then truncate in place; the node keeps its descriptor)")
            elif re.search(r"\b(postfiatd|rippled|xrpld)\b.*\blogrotate\b", post):
                how.add("postrotate asks the node to close and reopen its log")
            else:
                bad.append("%s %s" % (inv["id"], r["file"]))
        if bad:
            check("node-log-reopen", "FAIL", "rule renames the log but nothing makes the node reopen it: " + ", ".join(bad))
        else:
            check("node-log-reopen", "OK", "; ".join(sorted(how)))

    # double coverage
    if not have_lr or lr_missing:
        check("double-coverage", "UNKNOWN", "logrotate rule files missing from the snapshot")
    else:
        ids = sorted(set((inv["id"], inv["state"]) for inv, r in covering))
        if len(ids) > 1:
            check("double-coverage", "WARN", "the node log is rotated by %d separate logrotate runs with state files %s" % (
                len(ids), ", ".join("%s=%s" % x for x in ids)))
        else:
            check("double-coverage", "OK", "%d logrotate run(s) cover the node log" % len(ids))

    # dead jobs
    if unknown_guard or unlisted or unread_scripts:
        check("dead-jobs", "UNKNOWN", "guard target, directory listing or script content not in the snapshot: " +
              ", ".join(sorted(set(unknown_guard + unlisted + unread_scripts))))
    elif dead:
        check("dead-jobs", "WARN", "scheduled but never does anything here: " + ", ".join(dead))
    elif not jobs:
        check("dead-jobs", "UNKNOWN", "no job to check")
    else:
        check("dead-jobs", "OK", "no job is switched off by its own guard")

    # overlap
    if S.t is None or not jobs:
        check("overlap", "UNKNOWN", "no time line or no job")
    else:
        multi = sorted((t, ids) for t, ids in fire_map.items() if len(ids) > 1)
        if multi:
            check("overlap", "WARN", "%d minute(s) in the next %d days start more than one job; first: %s %s" % (
                len(multi), horizon_days, fmt_t(multi[0][0]), "+".join(multi[0][1])))
        else:
            check("overlap", "OK", "no minute in the next %d days starts more than one job" % horizon_days)

    # rotated files
    logdir = os.path.dirname(node_log)
    base = os.path.basename(node_log)
    rot = []
    if logdir in S.dirs:
        w("log directory %s:" % logdir)
        for n in S.dirs[logdir]:
            st = S.stat[logdir + "/" + n]
            w("    %-40s %12d bytes  modified %s" % (n, st["size"], fmt_t(st["mtime"])))
        fmt = None
        for inv, r in covering:
            if "dateext" in r["opts"]:
                fmt = r["opts"].get("dateformat", "-%Y%m%d")
        if fmt:
            rx, order = dateformat_regex(fmt)
            for n in S.dirs[logdir]:
                m = re.match("^" + re.escape(base) + rx + r"(\.gz|\.bz2|\.xz|\.zst)?$", n) if rx else None
                if m:
                    v = dict(zip(order, m.groups()))
                    if "s" in v:
                        e = int(v["s"])
                    else:
                        e = timegm(int(v.get("Y", 1970)), int(v.get("m", 1)), int(v.get("d", 1)),
                                   int(v.get("H", 0)), int(v.get("M", 0)), int(v.get("S", 0)))
                    rot.append((e, n, S.stat[logdir + "/" + n]))
            rot.sort()
            has_minute = "s" in order or ("H" in order and "M" in order)
        else:
            has_minute = False
            for n in S.dirs[logdir]:
                if re.match("^" + re.escape(base) + r"\.\d+(\.gz|\.bz2|\.xz|\.zst)?$", n):
                    rot.append((S.stat[logdir + "/" + n]["mtime"], n, S.stat[logdir + "/" + n]))
            rot.sort()
    if logdir not in S.dirs or not covering:
        check("rotation-on-schedule", "UNKNOWN", "no log directory listing or no rule for the node log in the snapshot")
        check("retention", "UNKNOWN", "no log directory listing or no rule for the node log in the snapshot")
    else:
        w("rotated copies of the node log: %d" % len(rot))
        off = []
        for e, n, st in rot:
            owners = [inv["id"] for inv, r in covering if not inv["job"]["sched"].reboot and
                      inv["job"]["sched"].match(time.gmtime(e - e % 60))]
            w("    %s  name time %s  second %d of its minute  last write %+d s  %s" % (
                n, fmt_t(e), e % 60, st["mtime"] - e, "fits " + "+".join(sorted(set(owners))) if owners else "fits no scheduled run"))
            if not owners:
                off.append(n)
        gaps = [rot[k + 1][0] - rot[k][0] for k in range(len(rot) - 1)]
        if gaps:
            w("    time between rotations (s): " + " ".join(str(g) for g in gaps))
        if not rot:
            check("rotation-on-schedule", "UNKNOWN", "no rotated copy in the listing yet")
        elif not has_minute or utc is not True:
            check("rotation-on-schedule", "UNKNOWN", "rotated names carry no time of day, or the time zone is not known to be UTC")
        elif off:
            check("rotation-on-schedule", "WARN", "rotated copies whose name time fits no scheduled logrotate run: " + ", ".join(off))
        else:
            check("rotation-on-schedule", "OK", "all %d rotated copies carry a name time inside a minute in which a covering logrotate run fires" % len(rot))
        keep = None
        for inv, r in covering:
            if r["opts"].get("rotate", "").isdigit():
                keep = int(r["opts"]["rotate"]) if keep is None else min(keep, int(r["opts"]["rotate"]))
        if keep is None:
            check("retention", "UNKNOWN", "no 'rotate N' in the rule for the node log")
        elif len(rot) > keep:
            check("retention", "WARN", "%d rotated copies, rule keeps %d" % (len(rot), keep))
        else:
            check("retention", "OK", "%d rotated copies, rule keeps %d" % (len(rot), keep))
        cur = S.stat.get(node_log)
        thr = None
        for inv, r in covering:
            if "size" in r["opts"]:
                thr = parse_size(r["opts"]["size"])
        if cur and cur["kind"] != "-" and rot and S.t and S.t > rot[-1][0]:
            age = S.t - rot[-1][0]
            rate = cur["size"] / age
            w("    live log: %d bytes, %d s after the last rotation: %.1f bytes/s (derived)" % (cur["size"], age, rate))
            if thr and rate > 0:
                cross = rot[-1][0] + thr / rate
                nxt = None
                for inv, r in covering:
                    for f in inv["job"].get("fires", []):
                        if f >= cross and (nxt is None or f < nxt):
                            nxt = f
                            break
                w("    threshold %d bytes would be crossed about %s; first covering run after that: %s (derived, assumes the rate holds)" % (
                    thr, fmt_t(int(cross)), fmt_t(nxt) if nxt else "beyond the horizon"))
        tot = sum(st["size"] for e, n, st in rot) + (cur["size"] if cur and cur["kind"] != "-" else 0)
        w("    bytes held by the live log and its rotated copies: %d" % tot)

    # state files
    if not invocations:
        check("state-files", "UNKNOWN", "no logrotate run found")
    else:
        notes = []
        verdict = "OK"
        for inv in invocations:
            body = S.files.get(inv["state"])
            logs = set()
            for r in inv["rules"]:
                for p in r["patterns"]:
                    for q in S.stat:
                        if fnmatch.fnmatch(q, p) and S.exists(q, "f") is True:
                            logs.add(q)
            if body is None or not logs or lr_missing:
                verdict = "UNKNOWN" if verdict != "WARN" else verdict
                notes.append("%s: %s" % (inv["id"], "state file %s not in snapshot" % inv["state"] if body is None
                                         else "no covered log could be probed in the snapshot"))
                continue
            listed = set(m.group(1) for l in body if l for m in [re.match(r'^"(.*)" ', l)] if m)
            miss = sorted(logs - listed)
            st = S.stat.get(inv["state"])
            w("%s state file %s: %d entries%s" % (inv["id"], inv["state"], len(listed),
                                                   ", modified " + fmt_t(st["mtime"]) if st and st["kind"] != "-" else ""))
            for l in body[1:]:
                if l:
                    w("    " + l)
            if miss:
                verdict = "WARN"
                notes.append("%s: state file %s does not list %s" % (inv["id"], inv["state"], ", ".join(miss)))
            else:
                notes.append("%s: state file lists every existing log it was probed for (%d)" % (inv["id"], len(logs)))
        check("state-files", verdict, "; ".join(notes))

    w("")
    w("checks:")
    for name, verdict, why in checks:
        w("%-7s %-22s %s" % (verdict, name, why))
    tally = dict((v, sum(1 for c in checks if c[1] == v)) for v in ("OK", "WARN", "FAIL", "UNKNOWN"))
    w("summary: %d OK, %d WARN, %d FAIL, %d UNKNOWN" % (tally["OK"], tally["WARN"], tally["FAIL"], tally["UNKNOWN"]))
    if S.redactions is not None:
        w("redactions made by the collector: %d" % S.redactions)
    return "\n".join(out) + "\n", checks


def main(argv):
    if len(argv) >= 1 and argv[0] == "collect":
        return collect(argv[1:])
    if len(argv) >= 2 and argv[0] == "analyze":
        node_log = "/var/log/postfiatd/debug.log"
        if "--node-log" in argv:
            node_log = argv[argv.index("--node-log") + 1]
        with open(argv[1]) as f:
            text, checks = analyze(f.read(), node_log)
        sys.stdout.write(text)
        return 1 if any(c[1] == "FAIL" for c in checks) else 0
    sys.stderr.write("usage: cronaudit.py collect --pid PID [--extra PATH]... > snapshot.txt\n"
                     "       cronaudit.py analyze snapshot.txt [--node-log PATH]\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
