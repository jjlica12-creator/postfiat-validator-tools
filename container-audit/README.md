# Container runtime audit — runbook

`pf_container_audit.py` reads `docker inspect` JSON and grades 15 runtime settings of a
validator container. It is read-only: it never calls Docker itself, drops every `Env` key
before any check runs, only echoes a whitelisted subset of the inspect data, and redacts
key-shaped strings (`n…` node/validator keys, `s…` seeds, upper-case 64-hex) in all output.

```bash
sudo docker inspect postfiatd | sudo python3 pf_container_audit.py - --format text   # table
sudo docker inspect postfiatd | sudo python3 pf_container_audit.py - > audit.json      # JSON
sudo bash crosscheck.sh postfiatd audit.json        # second method, row by row
python3 selftest.py                                 # offline, fixtures only, no Docker
bash mutants.sh                                     # proves the self-test can fail
```

Exit codes: 0 all PASS, 1 a WARN, 2 a FAIL, 3 bad input. `sudo` on python is only needed
to `stat` the json log under `/var/lib/docker` (or pass `--log-size BYTES`).
Admin ports default to 5005, 6005, 6006, 50051; change with `--admin-ports`.

Every fix below is a **recommendation**. Anything that changes `docker run`/compose
settings needs the container to be **recreated (a restart)**: do it only in a planned
maintenance window, one change at a time, after checking the validator is not mid-incident.

| Check | WARN / FAIL means | Safe fix (recommendation) |
| --- | --- | --- |
| `state` | container not running | Read `docker logs --tail 200` first; start it only after you know why it stopped. |
| `restart_policy` | `no` (FAIL) or `on-failure` (WARN): stays down after a reboot or daemon restart | `restart: unless-stopped` in compose. |
| `log_rotation` | json-file without `max-size` grows until the disk is full | `logging: {driver: json-file, options: {max-size: "100m", max-file: "10"}}` (≈1 GiB budget). Applies to new containers only. |
| `json_log_size` | current file above `max-size`: rotation is not working | Check the daemon/compose log options really apply to this container (`docker inspect -f '{{json .HostConfig.LogConfig}}'`). Never truncate the file under a running container without knowing the driver. |
| `memory_limit` | no limit: a leak can push the whole host into swap/OOM; a limit < 4 GiB risks the validator itself being OOM-killed | Measure peak first (`docker stats --no-stream` a few times a day for a week), then set `mem_limit` ≈ 1.5 × peak. Too low is worse than none. |
| `cpu_limit` | capped below 2 CPUs: consensus rounds can be missed under load | Remove the cap or raise it; on a dedicated host no cap is normal. |
| `healthcheck` | none defined (WARN) or failing (FAIL): Docker says "running" even if postfiatd is stuck | Add a compose `healthcheck` that calls admin `server_info` on 127.0.0.1 inside the container and checks `server_state`. Note: plain Docker does not restart unhealthy containers; keep an external alert as well. |
| `privileged` | privileged container = host root if postfiatd is compromised | Remove `privileged: true`; postfiatd needs no extra privileges. |
| `cap_add` | added capabilities (FAIL for SYS_ADMIN, NET_ADMIN, SYS_PTRACE, ALL, …) | Remove `cap_add`. |
| `network_mode` | `host` (WARN): publish rules do not apply, admin ports are only as private as `postfiatd.cfg` `ip=`; `none` (FAIL) | Use a bridge/compose network and publish only the peer port publicly. |
| `admin_ports` | an admin RPC/WS/gRPC port published on 0.0.0.0 or `::` (or `-P`) | Publish as `127.0.0.1:5005:5005`. Check from outside with a TCP connect from another host. |
| `mounts` | docker socket or host system dir mounted (FAIL); writable `.cfg` or anonymous volume (WARN) | Mount the config `:ro`. Give anonymous volumes a name in compose (or confirm they hold nothing needed) and add them to your backup / disaster-recovery inventory; `docker compose down -v` or `docker rm -v` deletes anonymous volumes. |
| `image_pin` | moving tag (`latest`, `*-latest`, `main`): a pull + recreate can silently change the version | Record the running digest (`docker image inspect -f '{{json .RepoDigests}}' <image id>`) and, at the next planned upgrade, pin `image: repo@sha256:<digest>`. |
| `restart_count` | > 0 (WARN) or > 5 (FAIL, crash loop) since the container was created | Read the logs around each start (`docker inspect -f '{{.State.StartedAt}}'`, `docker logs --since`). |
| `oom_killed` | last exit was an OOM kill | Check host memory and the `memory_limit` row; raise or remove the limit. |

## Verifying a result yourself
`crosscheck.sh` re-derives every row with `docker inspect -f` Go templates and `stat`, then
compares it with the auditor's JSON via `jq` (MATCH/MISMATCH table, exit 1 on any mismatch).
The json log is live, so that row accepts growth of 0–1 MiB between the two reads as long as
both reads fall on the same side of `max-size`. Feed it a tampered `audit.json` to see it fail.
