## 2. Host command

One collection, started 2026-12-28T16:29:37Z and ended 16:44:41Z (clock of the machine that ran ssh), ssh exit code 0:

```
ssh HOST 'bash -s 16 60' < host-collect.sh > collect.txt 2> collect.err
```

`collect.err` (the collector hashes its own output on the host before it leaves):

```
host_sha256 709803e1936647d2d400c2aa40c7c8303cbe5aaf40fefa0556e16fc2d7c1424b  -
```

The collector reads `/proc/vmstat`, `/proc/PID/stat`, `/proc/PID/status`, `/proc/meminfo`, `/proc/pressure/memory`, `/proc/pressure/io`, the container cgroup's `memory.stat`, `memory.swap.current` and `memory.pressure`, calls `sudo docker inspect` three times (process id, and start time with restart count before and after), calls the unprivileged `server_info` once per sample, and runs `sadf -d FILE -- -W` and `-- -B` on the nine sysstat files. It writes nothing on the host. The host name column of `sadf` is cut off on the host.
