#!/usr/bin/env python3
"""page-cache collector. Read-only: for every regular file the node process has
open (/proc/PID/fd), every file it has mapped (/proc/PID/maps) and every regular
file in the directories of the open files, asks the kernel how many of the
file's pages are in the page cache (the cachestat system call, Linux 6.5+; no
file content is read and nothing is mapped). A file on an overlay filesystem
(the container image) keeps its pages in the layer file underneath, so the
layer directories named in /proc/PID/mountinfo are searched for it and the
layer file is asked instead (via=upper or via=lowerN). When the fincore
program is installed it is also run on every file in the first and the last
sample as a second opinion ("fc" lines); when it is not, the collector says
so ("@tools fincore=missing"). Also reads the container cgroup's
memory.stat, the host's /proc/meminfo, and makes one unprivileged server_info
call per sample for the ledger number. Prints to stdout, writes nothing.
Files are printed as role, directory label (d1, d2, ... in order of first
sight; the paths are never printed) and base name for known kinds of file;
any other file is printed as role "other" with a number instead of its name.
Use:  ssh HOST 'sudo python3 - 16 60' < host-collect.py > collect.txt 2> collect.err
Arguments: samples (16), seconds between samples (60), container name (postfiatd).
For tests: ROOT=<dir> uses <dir>/proc, <dir>/sys and <dir>/seq, PID=<n> instead
of docker, and reads the five cachestat numbers of a file F from F.cs."""
import ctypes, errno, hashlib, os, re, stat, subprocess, sys, time

N = int(sys.argv[1]) if len(sys.argv) > 1 else 16
IV = float(sys.argv[2]) if len(sys.argv) > 2 else 60
C = sys.argv[3] if len(sys.argv) > 3 else "postfiatd"
ROOT = os.environ.get("ROOT", "")
SYS_CACHESTAT = 451          # same number on every architecture
DIR_CAP = 200                # regular files listed per directory
CG_KEYS = ("anon", "file", "kernel", "shmem", "file_mapped", "file_dirty", "file_writeback",
           "inactive_file", "active_file", "workingset_refault_file",
           "workingset_activate_file", "pgscan", "pgsteal")
MI_KEYS = ("MemTotal", "MemFree", "MemAvailable", "Buffers", "Cached", "SwapCached",
           "Active(file)", "Inactive(file)", "Dirty", "Writeback", "Mapped", "Shmem")
OUT = []


def emit(s):
    OUT.append(s)
    sys.stdout.write(s + "\n")


class Range(ctypes.Structure):
    _fields_ = [("off", ctypes.c_uint64), ("len", ctypes.c_uint64)]


class Stat(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in
                ("cache", "dirty", "writeback", "evicted", "recently_evicted")]


LIBC = None if ROOT else ctypes.CDLL(None, use_errno=True)


def cachestat(path):
    """-> (five page counts) or a one-word reason."""
    if ROOT:
        try:
            with open(path + ".cs") as f:
                w = f.read().split()
            return tuple(int(x) for x in w) if len(w) == 5 else "nosys"
        except OSError:
            return "nosys"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY | getattr(os, "O_NOATIME", 0))
    except OSError as e:
        return errno.errorcode.get(e.errno, "error").lower()
    try:
        r, s = Range(0, 0), Stat()
        if LIBC.syscall(SYS_CACHESTAT, fd, ctypes.byref(r), ctypes.byref(s), 0) != 0:
            e = ctypes.get_errno()
            return "nosys" if e == errno.ENOSYS else errno.errorcode.get(e, "error").lower()
        return (s.cache, s.dirty, s.writeback, s.evicted, s.recently_evicted)
    finally:
        os.close(fd)


def role(name):
    """Kind of file from its base name; None means the name is not printed."""
    if name in ("nudb.dat", "nudb.key", "nudb.log"):
        return "store_" + name[5:]
    if name.endswith(".db"):
        return "sqlite_db"
    if name.endswith(".db-wal"):
        return "sqlite_wal"
    if name.endswith(".db-shm"):
        return "sqlite_shm"
    if name.endswith(".db-journal"):
        return "sqlite_journal"
    if name == "debug.log":
        return "debug_log"
    if re.fullmatch(r"debug\.log[-.][0-9A-Za-z.-]+", name):
        return "debug_log_old"
    if re.fullmatch(r"[A-Za-z0-9_+.-]+\.so(\.[0-9]+)*", name):
        return "library"
    if name in ("postfiatd", "rippled"):
        return "binary"
    return None


def inspect():
    if ROOT:
        return "StartedAt=test RestartCount=0"
    return subprocess.run(["docker", "inspect", "-f",
                           "StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}}", C],
                          capture_output=True, text=True).stdout.strip()


def ledger():
    if ROOT:
        try:
            return open(ROOT + "/seq").read().strip()
        except OSError:
            return ""
    try:
        import urllib.request
        b = urllib.request.urlopen(urllib.request.Request(
            "http://127.0.0.1:5005", data=b'{"method":"server_info"}'), timeout=5).read().decode()
        m = re.search(r'"validated_ledger":\{[^}]*?"seq":(\d+)', b)
        return m.group(1) if m else ""
    except Exception:
        return ""


def kv(path, keys, sep):
    """'key value' lines -> ' key=value' words for the wanted keys, or None."""
    try:
        got = {}
        with open(path) as f:
            for line in f:
                w = line.replace(sep, " ").split()
                if len(w) >= 2 and w[0] in keys:
                    got[w[0]] = w[1]
    except OSError:
        return None
    if any(k not in got for k in keys):
        return None
    return "".join(" %s=%s" % (k, got[k]) for k in keys)


DIRS, OTHERS = {}, {}
FINCORE = os.environ.get("FINCORE") or next(
    (d + "/fincore" for d in ("/usr/bin", "/bin", "/usr/sbin", "/sbin", "/usr/local/bin")
     if os.access(d + "/fincore", os.X_OK)), "") if not ROOT or os.environ.get("FINCORE") else ""


def fincore(path):
    """Pages in core as the fincore program counts them, or None."""
    try:
        o = subprocess.run([FINCORE, "--raw", "--noheadings", "--output", "PAGES", path],
                           capture_output=True, text=True, timeout=20)
        w = o.stdout.split()
        return int(w[0]) if o.returncode == 0 and len(w) == 1 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def overlays(P):
    """Mounts of the process, longest mount point first:
    [(mount point, layer directories or None when not an overlay, has upper)]."""
    out = []
    try:
        with open("%s/proc/%s/mountinfo" % (ROOT, P)) as f:
            for line in f:
                a, _, b = line.partition(" - ")
                w, v = a.split(), b.split()
                if len(w) < 5 or len(v) < 3:
                    continue
                if v[0] != "overlay":
                    out.append((w[4].rstrip("/"), None, False))
                    continue
                o = dict(x.partition("=")[::2] for x in v[2].split(","))
                layers = ([o["upperdir"]] if o.get("upperdir") else []) + \
                    [x for x in o.get("lowerdir", "").split(":") if x]
                out.append((w[4].rstrip("/"), layers, bool(o.get("upperdir"))))
    except OSError:
        return None
    return sorted(out, key=lambda x: -len(x[0]))


def real_file(ov, target):
    """(path to ask, via) for a file of the container: itself, or its layer file."""
    for mp, layers, has_upper in ov or []:
        if target == mp or target.startswith(mp + "/"):
            if layers is None:
                break
            rel = target[len(mp):]
            for k, d in enumerate(layers):
                p = ROOT + d + rel
                try:
                    if stat.S_ISREG(os.lstat(p).st_mode):
                        return p, ("upper" if has_upper and k == 0 else
                                   "lower%d" % (k if has_upper else k + 1))
                except OSError:
                    pass
            return None, "overlay"
    return "", "direct"


def label(table, key, prefix):
    if key not in table:
        table[key] = "%s%d" % (prefix, len(table) + 1)
    return table[key]


def sample(P, ov, with_fincore):
    """One pass: files by descriptor, then by mapping, then by directory."""
    found, order, bad = {}, [], 0   # (dev, ino) -> [path to open, target path, set(src), nfd]
    pr = "%s/proc/%s" % (ROOT, P)

    def add(key, openpath, target, src):
        if key not in found:
            found[key] = [openpath, target, [], 0]
            order.append(key)
        if src not in found[key][2]:
            found[key][2].append(src)
        if src == "fd":
            found[key][3] += 1
    try:
        fds = sorted(os.listdir(pr + "/fd"), key=lambda x: int(x) if x.isdigit() else -1)
    except OSError:
        emit("fds missing")
        fds = None
    for n in fds or []:
        p = "%s/fd/%s" % (pr, n)
        try:
            st, target = os.stat(p), os.readlink(p)
        except OSError:
            bad += 1
            continue
        if stat.S_ISREG(st.st_mode) and target.startswith("/"):
            add((st.st_dev, st.st_ino), p, target, "fd")
    try:
        with open(pr + "/maps") as f:
            maps = f.read().splitlines()
    except OSError:
        emit("maps missing")
        maps = []
    seen = set()
    for line in maps:
        w = line.split(None, 5)
        if len(w) < 6 or not w[5].startswith("/") or w[4] == "0" or w[5] in seen:
            continue
        seen.add(w[5])
        target = w[5][:-10] if w[5].endswith(" (deleted)") else w[5]
        p = "%s/root%s" % (pr, target)
        try:
            st = os.stat(p)
        except OSError:
            bad += 1
            continue
        if stat.S_ISREG(st.st_mode) and str(st.st_ino) == w[4]:
            add((st.st_dev, st.st_ino), p, target, "map")
        else:
            bad += 1
    skipped = 0
    for d in sorted({os.path.dirname(found[k][1]) for k in order if "fd" in found[k][2]}):
        base = "%s/root%s" % (pr, d)
        try:
            names = sorted(os.listdir(base))
        except OSError:
            bad += 1
            continue
        took = 0
        for nm in names:
            try:
                st = os.lstat(base + "/" + nm)
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            if took >= DIR_CAP:
                skipped += 1
                continue
            took += 1
            add((st.st_dev, st.st_ino), base + "/" + nm, d + "/" + nm, "dir")
    for key in order:
        openpath, target, src, nfd = found[key]
        gone = target.endswith(" (deleted)")
        if gone:
            target = target[:-10]
        d, nm = os.path.dirname(target), os.path.basename(target)
        r = role(nm)
        if r is None:
            r, nm = "other", label(OTHERS, key, "o")
        try:
            size = os.stat(openpath).st_size
        except OSError:
            emit("x ino=%d role=%s dir=%s name=%s reason=stat" % (key[1], r, label(DIRS, d, "d"), nm))
            continue
        ask, via = real_file(ov, target)
        if ask is None:
            cs = "overlay"
        else:
            cs = cachestat(ask or openpath)
        head = "ino=%d role=%s dir=%s src=%s nfd=%d deleted=%d size=%d via=%s" % (
            key[1], r, label(DIRS, d, "d"), "+".join(src), nfd, 1 if gone else 0, size, via)
        if with_fincore and FINCORE and ask is not None:
            n = fincore(ask or openpath)
            emit("fc ino=%d pages=%s" % (key[1], "-" if n is None else n))
        if isinstance(cs, str):
            emit("x %s reason=%s name=%s" % (head, cs, nm))
        else:
            emit("f %s cache=%d dirty=%d writeback=%d evicted=%d recent=%d name=%s" % ((head,) + cs + (nm,)))
    emit("scan unreadable=%d dir_skipped=%d" % (bad, skipped))


def main():
    if ROOT:
        P = os.environ.get("PID", "1")
    else:
        P = subprocess.run(["docker", "inspect", "-f", "{{.State.Pid}}", C],
                           capture_output=True, text=True).stdout.strip()
    G = None
    try:
        with open("%s/proc/%s/cgroup" % (ROOT, P)) as f:
            for line in f:
                if line.startswith("0::"):
                    G = ROOT + "/sys/fs/cgroup" + line[3:].strip()
    except OSError:
        pass
    emit("@begin collector=1 kernel=%s page=%d n=%d interval=%g method=cachestat" % (
        os.uname().release if not ROOT else "test", os.sysconf("SC_PAGE_SIZE") if not ROOT else 4096, N, IV))
    emit("@tools fincore=%s" % ("present" if FINCORE else "missing"))
    ov = overlays(P)
    emit("@overlay %s" % ("missing" if ov is None else "mounts=%d layers=%d" % (
        sum(1 for x in ov if x[1] is not None), sum(len(x[1] or []) for x in ov))))
    emit("@container before " + inspect())
    for i in range(1, N + 1):
        emit("@sample %d t_ns=%d" % (i, time.time_ns() if not ROOT else int(open(ROOT + "/t_ns").read())))
        sample(P, ov, i in (1, N))
        c = kv(G + "/memory.stat", CG_KEYS, " ") if G else None
        emit("cg" + c if c else "cg missing")
        m = kv(ROOT + "/proc/meminfo", MI_KEYS, ":")
        emit("mi" + m if m else "mi missing")
        emit("led " + ledger())
        emit("@done %d t_ns=%d" % (i, time.time_ns() if not ROOT else int(open(ROOT + "/t_ns").read()) + 1))
        if i < N:
            if ROOT:
                h = os.environ.get("STEP")
                if h:
                    subprocess.run(["sh", h, str(i)])
            else:
                time.sleep(IV)
    emit("@container after " + inspect())
    emit("@end")
    sys.stdout.flush()
    sys.stderr.write("host_sha256 %s\n" % hashlib.sha256(("\n".join(OUT) + "\n").encode()).hexdigest())


main()
