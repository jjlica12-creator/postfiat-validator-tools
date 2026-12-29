## 2. Host command

Run once, from the operator's machine, 15:06:46 to 15:21:51 UTC on 2026-12-29:

```
ssh HOST 'sudo bash -s 16 60' < host-collect.sh > sample-run/collect.txt 2> sample-run/collect.err
```

The script is sent over the connection and is not stored on the host. It
reads `/proc/PID/io`, the links in `/proc/PID/fd`, the files in
`/proc/PID/fdinfo`, calls `stat` through the descriptor links, asks Docker for
the container's process id, start time and restart count, and makes one
unprivileged `server_info` call per sample for the ledger number. It writes
nothing on the host; its output goes to stdout and the hash of that output to
stderr (`collect.err`). The local hash and the host hash in section 1 are
equal. Container start time and restart count are the same before and after
(`@container` lines in section 1): nothing was restarted.

`collect.txt` holds no address, host name or key: paths inside the container,
descriptor numbers, open flags, sizes, device and inode numbers, process
counters and ledger numbers only.
