#!/usr/bin/env python3
"""Ask the kernel for the cached pages of a container's main program twice:
through the container's own (overlay) path, and through the image layer file
that holds the data. Read-only; prints two lines and no path.
Use: ssh HOST 'sudo python3 - postfiatd' < overlay-check.py"""
import ctypes, os, subprocess, sys


class Range(ctypes.Structure):
    _fields_ = [("off", ctypes.c_uint64), ("len", ctypes.c_uint64)]


class Stat(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in ("cache", "dirty", "writeback", "evicted", "recent")]


def ask(path):
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOATIME", 0))
    try:
        s = Stat()
        if ctypes.CDLL(None, use_errno=True).syscall(451, fd, ctypes.byref(Range(0, 0)), ctypes.byref(s), 0):
            return "errno=%d" % ctypes.get_errno()
        return "size=%d cache=%d evicted=%d" % (os.fstat(fd).st_size, s.cache, s.evicted)
    finally:
        os.close(fd)


C = sys.argv[1] if len(sys.argv) > 1 else "postfiatd"
P = subprocess.run(["docker", "inspect", "-f", "{{.State.Pid}}", C], capture_output=True, text=True).stdout.strip()
exe = os.readlink("/proc/%s/exe" % P)
print("program=%s overlay_path %s" % (os.path.basename(exe), ask("/proc/%s/root%s" % (P, exe))))
for line in open("/proc/%s/mountinfo" % P):
    a, _, b = line.partition(" - ")
    w, v = a.split(), b.split()
    if len(w) > 4 and w[4] == "/" and v and v[0] == "overlay":
        o = dict(x.partition("=")[::2] for x in v[2].split(","))
        layers = ([o["upperdir"]] if o.get("upperdir") else []) + o.get("lowerdir", "").split(":")
        for k, d in enumerate(layers):
            if os.path.isfile(d + exe):
                print("program=%s layer_file layer=%d_of_%d %s" % (os.path.basename(exe), k + 1, len(layers), ask(d + exe)))
                break
