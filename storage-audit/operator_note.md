# Operator note: storage and ledger retention on a Docker postfiatd validator

Measured on a Post Fiat testnet validator (postfiatd 1.0.9, Docker, Ubuntu, 82 GB root disk)
on 2026-12-09, 20:28–21:18 UTC. Everything was read-only: no restart, no config change and no
image change (the before/after `docker inspect` diff exits 0). Claude Code did the work under
the operator's direction.

## 1. What the node is configured to keep (non-secret keys only)
`[node_db] type=NuDB, online_delete=512, advisory_delete=0`; `[ledger_history] 256`;
`[database_path] /var/lib/postfiatd/db` (a Docker named volume).

## 2. How online_delete behaves (measured)
- The node keeps between `online_delete` and `2 × online_delete` ledgers, so here 512–1,024.
  Measured over 50 samples: min 513, max 1,005 (plus 1,024 in the pre-run test).
- When the retained count reaches about 2 × online_delete, the node rotates. The oldest 512
  ledgers are dropped, NuDB switches to a fresh backend directory and the old one is deleted.
  Two rotations were seen. The first was in the test run at 20:27:32→20:27:37: 1,024 → 514
  ledgers, DB 21.8 → 17.0 MB. The second was in the main run at 20:52:31→20:53:31:
  `8764205-8765209` → `8764717-8765229`, DB 19.96 → 11.13 MB. They were about 25.9 min apart,
  which fits 512 ledgers × 3.04 s (the measured ledger interval).
- DB size is a sawtooth, not a trend. Over the window it ranged 11.1–24.8 MB (NuDB + SQLite +
  WAL). With online_delete=512 the database **does not grow over time**.

## 3. Everything that uses disk because of the validator
| Component | Now | Cap | What sets the cap |
|---|---|---|---|
| DB volume (NuDB + SQLite) | 22.3 MB | ~25 MB observed max | online_delete=512 |
| debug.log + rotations | 186 MB | ~289 MB (script estimate); ~258 MB observed | in-container logrotate: size 100M, rotate 5, compress, delaycompress (rotates about every 9 h at ~113 MB) |
| Docker json-file stdout log | 954 MB | 1.0 GB | `max-size 100m, max-file 10` on the container |
| Container image | 8.29 GB | fixed per image; **×2 during an update** until the old image is pruned | operator |
| systemd journal (host) | 126 MB (12 days) | 4 GiB (journald default: 10% of fs, max 4 GiB) | journald |

## 4. Days-to-full: what can and cannot be claimed
- The script **refused to project**. Its rule needs ≥10 samples over at least 2 online_delete
  rotations (≥3,114 s at the measured 3.04 s/ledger), and this run covered 2,944 s. Result:
  `projection: INSUFFICIENT_DATA`. This is reported as the result. No number was made up.
- For transparency only (this is **not** a projection): the raw window slope of
  filesystem-used was 0.774 GB/day. Debug logs (+10.0 MB), the DB sawtooth (+7.1 MB) and the
  Docker json log make up most of the +30.3 MB in the window, and all of them are capped
  (table above). A straight line from this window would claim ~89 days to full, which is wrong.
  Once the caps are reached, those components stop adding net bytes.
- What can be said: the capped components can add at most about 4.3 GB more on this host
  (journal to 4 GiB is the largest part), against 69.1 GB free. The only uncapped risk found
  is container image updates that leave old images behind (8.29 GB each).
- A real days-to-full needs a longer series, e.g. one daily `df` sample for ≥14 days. The
  host's existing daily disk job stores only today's percentage, so no history exists yet.

## 5. Recommended thresholds for operators
| Check | WARN | CRIT | Why |
|---|---|---|---|
| Disk free | < 20% | < 10% | general headroom for updates and journals |
| Free vs image size | < 2 × image size | < 1 × image size | an update needs room for a second image |
| Retained ledgers | > 2 × online_delete + 25%, or a gap (more than one range), or < 0.5 × online_delete | > 3 × online_delete | above 2× means deletion is stalled and the DB will grow without limit |
| advisory_delete | = 1 without a `can_delete` job | — | deletion waits forever otherwise |
| Days to full (only with ≥14 days of daily samples) | < 30 d | < 7 d | do not alert on a short-window slope |
| Docker log options | no `max-size` / `max-file` | — | the stdout json log is otherwise unbounded |

Retention advice: on a validator that does not serve history, `online_delete` 512–2,000 keeps
the DB in the tens of MB. Larger values grow the DB roughly linearly. Keep `ledger_history ≤
online_delete`.

## 6. Limits of this measurement
- The window is 49 min, with 1 rotation inside the main run and 1 in the test run. No
  multi-day series exists.
- Sizes are apparent file sizes (stat). `df` used also includes filesystem metadata and
  journal preallocation, so it does not equal the sum of directories.
- The audit script v1.0.0 does not yet measure the Docker json-file log or the journal. Those
  were measured with separate `du`/`find` commands, shown in the transcript.
