# Runbook: validator resource headroom

Run `sudo python3 headroom_audit.py run DIR --container postfiatd --json result.json` weekly
and after any change in peer count, version or host size. Everything below is for a planned
maintenance window. None of it is done by the tool.

| Result | What it means | What to do |
| --- | --- | --- |
| `C01_open_files` WARN/FAIL | The process is close to its soft file-descriptor limit. New peer connections and database files will start to fail. | Check peer count first. Raise the container's `nofile` ulimit (compose `ulimits:`) in a planned restart. |
| `C02_cgroup_pids` / `C03_threads` WARN/FAIL | Thread creation will fail soon. | Look for a thread leak (thread count rising between runs). Raise `pids_limit` or the unit's `TasksMax` in a planned change. |
| `C04_memory_maps` WARN/FAIL | `mmap` will fail; the process usually aborts. | Compare with earlier runs. Raising `vm.max_map_count` is a host change: plan it. |
| `C05_host_memory` WARN | Less than 15% of RAM is available. | Find what uses memory besides the validator (`ps` by RSS). Plan a larger instance or less history kept by the node. |
| `C05_host_memory` FAIL, or `C06_process_rss` FAIL | An OOM kill is likely. With no swap it comes without slowdown first. | Treat as urgent: plan a resize or a node-size change in the next window; consider a small swap file as a buffer. |
| `C07_swap` WARN/FAIL | The validator's pages are being swapped; consensus timing suffers. | Same as C05: more RAM or a smaller node. |
| `C08_cgroup_memory` WARN/FAIL | The container is near its own memory limit. | Raise or remove the limit in a planned restart, after checking C05. |
| `C09_oom` FAIL | The kernel has already killed a process in this cgroup. | Read `journalctl -k | grep -i oom` for the time and victim, then act as for C05. |
| `C09_oom` WARN | `oom_score_adj` is positive. | Set it to 0 or a negative value for the validator in a planned change. |
| `C10_conntrack` WARN/FAIL | The connection-tracking table is filling; new connections get dropped. | Look for a connection flood (`conntrack -S` if installed). Raising `nf_conntrack_max` is a host change. |
| `C11_system_files` WARN/FAIL | The whole host is running out of file handles. | Find the process with the most descriptors; the validator may be the victim, not the cause. |
| `C12_listen_backlog` WARN | Bursts of inbound connections can be dropped. | Raise `net.core.somaxconn` in a planned host change. |
| `C13_transparent_hugepage` WARN | THP `always` can stall a busy process during compaction. | Switch to `madvise` in a planned host change. |
| any `UNKNOWN` | The snapshot lacks a value. | Run `collect` as root; check the path in the note. |

Order of work when several checks are not PASS: C09 FAIL, then C05/C06/C07 (memory), then
C01 (descriptors), then the rest. After any change, run the audit again and keep both JSON
files.
