## 2. How the run was made

One collection on a Post Fiat testnet validator (postfiatd 1.0.9 in Docker,
2 CPUs, kernel 7.0.0-1018-aws), 2026-12-30 00:38:21 to 00:53:23 UTC, started
from another machine:

```
ssh HOST 'bash -s 16 60' < host-collect.sh > collect.txt 2> collect.err
```

16 samples, 60 seconds apart. The collector printed to stdout and wrote
nothing on the host. Before it, one 2-sample, 1-second probe with the same
script (00:38:12 UTC) to see that every line was readable on this kernel; the
probe is not part of the figures. After it, one look at which processes are
in the container's cgroup (see section 5). Nothing was restarted, changed,
installed or attached to. The host name and the validator key are left out;
the collector prints neither.
