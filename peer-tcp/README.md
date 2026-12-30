# peer-tcp

"How healthy is each of my validator's peer TCP connections, and which peers carry the traffic?"

[`NOTE.md`](NOTE.md) explains the per-connection statistics the Linux kernel keeps
(what `ss -tin` prints: RTT, bytes each way, retransmitted bytes, time held back by the peer's
window or the local buffer, time since data last arrived), with every source statement checked
against iproute2 v6.1.0, Linux v7.0 and postfiatd v1.0.9. The tools read those statistics for a
node's connections a few times over a window and report, per connection and in total: bytes per
validated ledger in each direction, each peer's share, retransmission share, RTT spread,
connections opened and closed, inbound against outbound, a cross-check against the namespace's
own counters, and 13 graded checks.

Read-only. Nothing is installed, no packet is sent, nothing attaches to the node, and nothing is
written on the host. **Peer addresses are replaced by labels (`peer01`, ...) inside the
collector, before anything is printed**, so no IP address is stored.

## Use

```
ssh HOST 'sudo bash -s 16 60' < host-collect.sh > collect.txt 2> collect.err    # 16 samples, 60 s apart
python3 peertcp.py collect.txt          # exit 0 OK, 1 WARN, 2 FAIL, 3 UNKNOWN, 4 not a collection
bash compare.sh collect.txt             # the main figures again in awk, side by side
bash make-report.sh RUN_DIR > RUN_DIR/REPORT.md
```

The collector needs root for `nsenter` (to list the sockets of the container's network
namespace with the host's own `ss`) and uses `docker inspect`, `curl` to the local admin port
for the ledger number, and bash. Arguments: samples, seconds between samples, container name
(`postfiatd`). `peertcp.py` takes `--listen PORT` (peer port, default 2559) and
`--other-ports A,B,...` (the node's other listening ports, default `5005,6005,6006,50051`).

For a node that does not run in a container, run `ss -Htin state established` on the host and
feed the collector's format; the analyzer does not care where the lines came from.

## Checks of the tools themselves

```
python3 selftest.py      # hand-worked fixture, every limit at and just below it, every UNKNOWN case, the collector on a made-up tree
python3 mutants.py       # one small error at a time in the analyzer and the collector; the self-test must notice each
bash check-refs.sh       # every row of refs.tsv against the tagged source file (needs network)
bash compare.sh fixtures/base.txt
```

## Files

| File | |
| --- | --- |
| `NOTE.md` | the operator note |
| `host-collect.sh` | collector |
| `peertcp.py` | analyzer |
| `recount.awk`, `compare.sh` | independent recount and comparison |
| `selftest.py`, `mutants.py`, `fixtures/base.txt`, `fixtures/EXPECTED.md` | tests; the fixture worked by hand |
| `refs.tsv`, `check-refs.sh` | source references as data, and their check |
| `make-report.sh` | report builder |
| `sample-run/` | one 15-minute run on a testnet validator: `collect.txt` (labels only), `REPORT.md`, and the outputs of the four checks |
| `SHA256SUMS` | hashes of every file in this folder |
