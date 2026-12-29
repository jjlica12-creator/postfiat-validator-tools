## 2. What was run

Node: a Post Fiat testnet validator, postfiatd 1.0.9 in Docker (container
`postfiatd`), 2 CPUs, kernel 7.0.0-1018-aws, online delete on. Host name,
address and validator key are left out. Run on 2026-12-29, 00:26:18 to
00:41:19 UTC (first to last sample stamp), once, from an operator machine:

```
ssh HOST 'sudo bash -s 16 60' < host-collect.sh > sample-run/collect.txt 2> sample-run/collect.err
```

16 samples, 60 s sleep between them. The script reads `/proc` files, asks
Docker for the container's process id and start time, and makes one
`server_info` call per sample. It prints to the ssh stream and writes nothing
on the host, not even a temporary file. The host hashed the stream as it left
(`host_sha256` in `collect.err`) and the local file has the same hash
(section 1). `collect.txt` is published as collected.

No restart and no configuration change: the two `@container` lines in
section 1 were taken before the first and after the last sample and show the
same `StartedAt` and `RestartCount=0`, and the process start time in every
`p` line is the same (check `same_process` in section 3).
