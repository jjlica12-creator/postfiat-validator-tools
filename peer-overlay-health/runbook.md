# Runbook: low peer count and peer churn (Post Fiat validator)

Scope: a Post Fiat (rippled-family) validator running in Docker as `postfiatd`, admin RPC on
`localhost:5005` inside the container, peer port `2559`. Every command in sections 2–3 is
read-only. Section 4 lists fixes that change things; those need a planned change window and
are **not** part of this read-only check.

## 1. Alert thresholds (defaults in `peer_overlay_health.py`)

| Metric (source) | WARN | CRIT | Why this level |
| --- | --- | --- | --- |
| Peer count, minimum over the window (`peers`) | < 10 | < 5 | Default `peers_max` is 21. Below 10 the node depends on few paths for proposals and validations; below 5 one bad peer can isolate it. |
| Outbound peers (`peers`, `inbound=false`) | < 3 | < 1 | Outbound slots are the ones the node chooses. 0 outbound means it can't dial out (DNS, egress firewall, `[ips]` list). |
| Inbound peers | 0 | – | 0 inbound for a whole window usually means the peer port isn't reachable from outside (cloud firewall, NAT, Docker port mapping). |
| Peer latency p90 (`peers.latency`) | > 800 ms | > 1500 ms | Baseline (testnet validator in Ireland, peers in 11 countries, 31 min, 671 readings): p50 154 ms, p90 414 ms, max 851 ms. A p90 near 1 s points to host or network trouble, not geography. |
| Peers on a different build than ours | > 25 % | – | A large share of peers on another build is normal during a rollout. Outside a rollout it means we're the odd one out. Check the version census. |
| Peer leaves per hour (joins/leaves between samples) | > 6 /h | > 21 /h | Baseline: 1 leave in 31 min (1.94 /h); `peer_disconnects` went up by 24 in 155 h of uptime (≈ 0.15 /h). 21 slots. More than 6 leaves/h replaces over a quarter of the slots every hour. 21/h replaces the whole set. Needs ≥ 30 min and ≥ 10 samples, otherwise INSUFFICIENT_DATA. |
| Peers in one /24 (or /48) | > 30 % | – | Proxy for "one provider/operator". Many peers behind one prefix fail together. |
| Peers declaring one `server_domain` | > 30 % | – | Same idea, but only for peers that set a domain. Few do, so this is weak evidence. |
| `peer_disconnects_resources` rising | any rise during the window | – | The node dropped peers because of load or resource limits. Check CPU, memory and I/O. |

Always INSUFFICIENT_DATA (no source has the data): real operator identity (neither `peers` nor
VHS names operators), and VHS peer links (the public topology currently returns
`link_count: 0`, so VHS can't confirm who is connected to whom).

## 2. First look (2 minutes, read-only)

```bash
# peers, state, disconnect counters
docker exec postfiatd curl -s localhost:5005 -d '{"method":"server_info"}' \
  | python3 -c 'import json,sys; i=json.load(sys.stdin)["result"]["info"]; print({k:i.get(k) for k in ("server_state","peers","peer_disconnects","peer_disconnects_resources","load_factor","uptime")})'
# inbound / outbound / versions / latency, without printing IPs or keys
docker exec postfiatd curl -s localhost:5005 -d '{"method":"peers"}' \
  | python3 -c 'import json,sys,collections as c; p=json.load(sys.stdin)["result"]["peers"]; print(len(p),"peers", sum(x.get("inbound",False) for x in p),"inbound", dict(c.Counter(x.get("version") for x in p)), "latency", sorted(x.get("latency",0) for x in p))'
# full check with thresholds (about 31 min)
python3 peer_overlay_health.py --samples 32 --interval 60 --out ./peer_run
```

## 3. Decision tree

1. **`server_state` is not `proposing`/`full`, and peers < 5.** The node is isolated. Run the
   health report and read the last 30 min of `debug.log` for `Peer:` / `Overlay:` warnings:
   `grep -E 'Overlay:(WRN|ERR)|Peer:(WRN|ERR)' /path/to/debug.log | tail -50`.
2. **Outbound = 0 (CRIT).** Egress problem. Test DNS and outbound TCP from the host. Look
   at the outbound firewall or security-group rules (read only). Check the container's
   socket table without changing anything:
   `nsenter -t $(docker inspect -f '{{.State.Pid}}' postfiatd) -n ss -tn state established | grep -c ':2559'`.
   (On a Docker bridge network the host's own `ss` doesn't see the container's peer sockets.)
3. **Inbound = 0 for a whole window (WARN).** Peer port unreachable. From **another** machine
   run `nc -vz <public-ip> 2559`. Compare with the VHS view of your node (`self_vhs_view` in
   the checker output: `inbound_count`). Look at the cloud firewall, `ufw status` and
   `docker port postfiatd`.
4. **Leaves/h above WARN with a normal peer count.** Peers come and go. If
   `peer_disconnects_resources` rose too, it's our own load: check `uptime`, `free -m` and
   `iostat`, and the load factor in server_info. If not, look at which peers left (hashed ids in
   `metrics.churn.events`). If the same few ids leave and come back, the problem is on their
   side and needs no action.
5. **Latency p90 above WARN.** Compare with `io_latency_ms` and host load. If only a couple of
   distant peers are slow, that's geography. If all peers got slower together, it's our host
   or uplink.
6. **Concentration WARN (/24 or domain).** No outage by itself. Note which prefix it is (hashed,
   re-link with `salt.key` on the host) and watch whether the count keeps growing.
7. **Version WARN.** Check the network version census. If most of the network moved to a
   newer build, plan the upgrade. If peers lag behind us, no action is needed.

Escalate (Telegram/on-call) when: any CRIT, or the same WARN on two runs in a row, or
`server_state` leaves `proposing` while peers < 10.

## 4. Fixes that change things (not read-only, need a change window)

These are listed so the operator knows the options. None were done as part of this check.
- Open or fix the peer port in the cloud firewall / Docker port mapping.
- Set `[peers_max]` or add `[ips_fixed]` entries for known good peers (config change + restart).
- Restart the container (costs validations: plan it, never during an incident you don't understand).

## 5. Privacy

The checker never writes peer IPs or node keys in clear text: they become HMAC ids
(`p-…`, `ip-…`, `net-…`) with a random salt kept in `<out>/salt.key` (mode 600). Keep that
file private. With it the operator can re-link an id to a peer on their own host. VHS geo
data is cut down to the country.
