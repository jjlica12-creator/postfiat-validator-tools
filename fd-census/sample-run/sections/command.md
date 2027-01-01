## 2. Command and sampling window

Run from the operator's workstation by Claude Code (an AI coding agent) under
the operator's direction. `HOST` stands for the validator host's SSH alias.

```
shasum -a 256 host-collect.sh      # c76e37d684c8353720659d90e0b51aafc704f2ad1d8eaf504c2e20c7ed94d7f9, taken before the run
ssh HOST 'sudo bash -s 16 60' < host-collect.sh > sample-run/collect.txt 2> sample-run/collect.err
```

- Started 2027-01-01 15:29:00 UTC, ended 15:44:05 UTC (workstation clock). First sample 15:29:02 UTC, last 15:44:04 UTC: 16 samples, 60 s apart, 902.499 s between the first and the last.
- Node: postfiatd 1.0.9 in Docker 29.1.3 on Ubuntu (kernel 7.0.0-1018-aws), a Post Fiat testnet validator (its key is not in this public folder). Validated ledgers 9415565 to 9415863 (298). 21 peers in every sample.
- Container `StartedAt` 2026-12-03T18:14:35Z and `RestartCount` 0 before and after (section 1). The collector was not changed after its hash was taken.
- `collect.err` holds one line, the SHA-256 the host computed over what it sent; it equals the SHA-256 of `collect.txt` as received (section 1).
- Read-only: `/proc` files, `docker inspect`, `ss` inside the node's network namespace, one `server_info` call per sample. The collector runs as root because `/proc/PID/fd` of another user's process cannot be read otherwise. Nothing was written, installed, restarted or reconfigured on the host, and nothing was attached to the node.
- `limit-origin.txt` in this folder is a second, separate set of read-only commands run three minutes after the samples (finding 6).
