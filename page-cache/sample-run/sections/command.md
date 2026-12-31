## 2. How the run was made

```
ssh HOST 'sudo python3 - 16 60' < host-collect.py > collect.txt 2> collect.err
```

One command on the validator host, started 2026-12-31 00:27:03 UTC and ended 2026-12-31 00:42:03 UTC (first and
last sample times in collect.txt): 16 samples, 60 seconds apart. The collector
was hashed before the run (SHA-256 in section 1) and not changed afterwards.
It reads `/proc/PID/fd`, `/proc/PID/maps`, `/proc/PID/mountinfo`, the listed
directories, the cgroup's `memory.stat`, `/proc/meminfo`, calls `cachestat` on
each file (opened read-only, without updating the access time), runs
`docker inspect` before and after and one `server_info` call per sample for the
ledger number. It writes nothing on the host and reads no file content.

Before the recorded run the collector was tried on the same host three times
(one sample, one sample, two samples) while it was being written; those outputs
are not part of this folder. After the run, `overlay-check.py` was run once
(`overlay-check.txt`). `fincore` is not installed on the host (`@tools
fincore=missing`) and nothing was installed.

Claude Code wrote the tools and made the run under the operator's direction.
