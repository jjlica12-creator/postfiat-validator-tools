## 2. Command and sampling window

Run from the operator's workstation by Claude Code (an AI coding agent) under
the operator's direction. `HOST` stands for the validator host's SSH alias.

```
shasum -a 256 host-collect.sh      # 6c7b6c26bddf1562ae7a47657fd8e65abff0b637e8296163a399a39ca619cc6d, taken before the run
ssh HOST 'bash -s 16 60' < host-collect.sh > sample-run/collect.txt 2> sample-run/collect.err
```

- Started 2026-12-31 04:26:00 UTC, ended 04:41:03 UTC (workstation clock). First sample 04:26:02 UTC, last 04:41:03 UTC: 16 samples, 60 s apart, 900.509 s between the first and last process reading.
- Node: postfiatd 1.0.9 in Docker on Ubuntu (kernel 7.0.0-1018-aws, 2 CPUs, 4 kB pages), Post Fiat testnet validator (its key is not shown in this public folder). Validated ledgers 9373837 to 9374135 (298).
- Container `StartedAt` 2026-12-03T18:14:35Z and `RestartCount` 0 before and after (section 1). The collector was not changed after its hash was taken.
- `collect.err` holds one line, the SHA-256 the host computed over what it sent; it equals the SHA-256 of `collect.txt` as received (section 1).
- Read-only: `/proc` and cgroup files, `docker inspect`, one `server_info` call per sample. Nothing was written, installed, restarted or reconfigured on the host.
