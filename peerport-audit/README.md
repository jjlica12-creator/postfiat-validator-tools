# peerport-audit: what does your peer port tell the internet?

A validator's peer port (default **2559**) must be reachable from the internet. Besides the
peer protocol it answers plain HTTPS requests from anyone: `GET /crawl`, `GET /health` and
`GET /vl/<publisher key>`. `peerport_audit.py` fetches them once, grades every field an
operator may not mean to publish and prints a redacted findings table.

Read-only. At most 5 connections per run (1 TLS handshake + 4 GETs). It never sends RPC
commands, never touches config, keys or containers. Python 3.8+ stdlib only;
`crosscheck.sh` needs `curl`, `jq` and `openssl`.

## Files

| File | Purpose |
| --- | --- |
| `peerport_audit.py` | `probe` (fetch, raw capture), `analyze` (grade + redacted table/JSON), `compare` (two vantage points), `selftest` |
| `fixtures/` + `make_fixtures.py` | 8 synthetic captures (TEST-NET IPs, fake keys) and their expected results |
| `mutants.sh` | Breaks one check or redaction at a time; the self-test must fail each time |
| `crosscheck.sh` | Re-derives 12 facts with curl/jq/openssl and compares them with a report |

## Usage

```bash
# 1. From a machine OUTSIDE the validator's network (what the internet sees)
python3 peerport_audit.py probe --host <validator-ip> --vantage external --out cap_ext.json
python3 peerport_audit.py analyze cap_ext.json --json rep_ext.json --md findings_ext.md
bash crosscheck.sh <validator-ip> 2559 rep_ext.json

# 2. On the validator host itself
python3 peerport_audit.py probe --host 127.0.0.1 --vantage on-host --out cap_host.json
python3 peerport_audit.py analyze cap_host.json --json rep_host.json

# 3. Differences between the two views (e.g. a firewall or proxy filtering /crawl)
python3 peerport_audit.py compare rep_ext.json rep_host.json

# Offline tests
python3 peerport_audit.py selftest && bash mutants.sh
```

`analyze` exits 0 = PASS (nothing above LOW), 1 = WARN (a MEDIUM finding), 2 = FAIL (HIGH),
3 = error, so it can run from a timer. **Keep `cap_*.json` private**: they hold raw IPs and
keys. Reports and tables are redacted (IPv4 to the first octet, IPv6 to the first group,
node keys to `first6...last4`); the self-test fails if a raw value from a fixture reaches a
report.

## Checks

| ID | Severity | What it means |
| --- | --- | --- |
| `PRIVATE_IP` | HIGH | An RFC 1918 / loopback / link-local / CGNAT / ULA address appears in any response body or header: internal layout (Docker bridge, VPC, private peers) is public |
| `TLS_PROTO_OLD` | HIGH | Handshake negotiated something older than TLS 1.2 |
| `CRAWL_VALIDATOR_KEY` | MEDIUM | `/crawl` `server.pubkey_validator` ties this IP to the validator's identity: a UNL validator can be found and targeted directly |
| `CRAWL_PEER_IPS` | MEDIUM | `/crawl` `overlay.active[].ip` publishes the addresses (and versions) of the peers this node talks to |
| `CRAWL_BUILD_VERSION`, `SERVER_HEADER_VERSION` | LOW | Exact build version (body and `Server:` header) |
| `CRAWL_OPS_TELEMETRY` | LOW | Uptime, load, state history and ledger range: shows restarts and maintenance windows |
| `CRAWL_PORTS_NONPEER` | LOW | The list of the node's other ports (wss, grpc, ...). Fine if they are bound to 127.0.0.1 — check with `ss -ltn` |
| `CRAWL_UNL_SOURCE_IP` | LOW | `unl.publisher_lists[].uri` shows the peer address a validator list was relayed from |
| `HEALTH_DETAIL` | LOW | `/health` returns which check fails when the node is unhealthy (expected behaviour) |
| `CRAWL_OPEN`, `CRAWL_UNL`, `HEALTH_STATUS`, `VL_SERVED`, `VL_NOT_SERVED`, `TLS_INFO`, `*_UNREACHABLE`, `CRAWL_CLOSED` | INFO | Context, no action |

## What a default node shows (sample, Dec 14, 2026, postfiatd 1.0.9 testnet validator)

External and on-host runs gave the **same 13 findings** (status WARN, no HIGH): the peer port
does not treat local and remote callers differently.

| Severity | ID | Value (redacted) |
| --- | --- | --- |
| MEDIUM | CRAWL_PEER_IPS | 21 of 21 peers listed with IP |
| MEDIUM | CRAWL_VALIDATOR_KEY | nHxxxx...xxxx (the validator's master key) |
| LOW | CRAWL_BUILD_VERSION / SERVER_HEADER_VERSION | 1.0.9 / `postfiatd-1.0.9` |
| LOW | CRAWL_OPS_TELEMETRY | uptime ≈ 10.5 days, load_factor 256 |
| LOW | CRAWL_PORTS_NONPEER | 6005/wss, 50051/grpc (both bound to 127.0.0.1 on that host) |
| LOW | CRAWL_UNL_SOURCE_IP | a peer's address in `publisher_lists[0].uri` |
| INFO | TLS_INFO / HEALTH_STATUS / VL_SERVED / VL_NOT_SERVED | TLSv1.3 AES-256-GCM, self-signed; /health 200; `/vl/<publisher>` 200; bare `/vl` 403 |

## Runbook: reducing exposure (documentation only)

These are the options postfiatd documents in its own `postfiatd-example.cfg` (`[crawl]`
section; `[peer_private]` section). Changing them means editing `postfiatd.cfg` and
**restarting the node** — plan it like any maintenance, outside a Dynamic UNL scoring window,
and re-run this audit afterwards. Nothing here is required: network crawlers and maps rely on
`/crawl`, and hiding it is a trade-off, not a fix.

1. **Decide what you want public.** Running the audit from outside is the ground truth;
   a reverse proxy or firewall can make the external view differ from the on-host one
   (`compare` shows it).
2. **Hide the validator identity → `[crawl]` with `server = 0`.** Removes the whole `server`
   block (validator key, version, uptime, load, ports). Keeps you on peer maps via `overlay`.
3. **Hide your peers → `overlay = 0`.** Stops publishing who you connect to.
4. **Hide validator-list details → `unl = 0`.** Low value either way; lists are public.
5. **Everything → a `[crawl]` stanza with the single value `0`.** `/crawl` is then refused.
   `counts` is already `0` by default (do not turn it on publicly).
6. **Strongest isolation → validator behind hub nodes.** `[peer_private] 1` asks peers not to
   broadcast your address and makes the node connect only to configured peers
   (`[ips_fixed]`). This is an architecture change: you then depend on those hubs.
7. **Never expose admin ports.** `CRAWL_PORTS_NONPEER` only lists port numbers; verify with
   `ss -ltn` (or `docker port <container>`) that 5005/6005/6006/50051 are on 127.0.0.1.
8. **`PRIVATE_IP` = act now.** Usually a private peer in `[ips_fixed]` on a public node, or a
   Docker-bridge address leaking through. Find the field named in the finding, then fix the
   peer config; re-run until the finding is gone.
9. **Keep the build current.** The version is public via the `Server:` header and the peer
   handshake no matter what `[crawl]` says.

## Limits

- Grades only what the port returns to an anonymous HTTPS client; it does not scan other
  ports or test the peer protocol itself.
- `PRIVATE_IP` looks for IPv4 literals anywhere and IPv6 literals in whole string values.
- Severity is an operator judgement, not a vulnerability score.
