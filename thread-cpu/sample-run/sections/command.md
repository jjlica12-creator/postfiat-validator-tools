## 2. What was run

Node: a Post Fiat testnet validator, postfiatd 1.0.9 in Docker (container
`postfiatd`), 2 CPUs, kernel 7.0.0-1018-aws. Host name, address and validator
key are left out. Run on 2026-12-28, 17:00:34 to 17:15:35 UTC (first to
last sample stamp), from an operator machine:

```
ssh HOST 'bash -s 16 60' < host-collect.sh > sample-run/collect.txt 2> sample-run/collect.err
```

16 samples, 60 s sleep between them. The script reads `/proc` files and makes
one `server_info` call per sample; it writes nothing on the host. The host
hashed the stream as it left (`host_sha256` in `collect.err`) and the local
file has the same hash (section 1). `collect.txt` is published as collected.
