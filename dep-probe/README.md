# dep-probe: what a validator depends on outside its own host

A validator quietly depends on outside services: the site it fetches its validator list
from, DNS resolvers, time sources, and the public endpoints its monitoring and alerts use.
`dep_probe.py` writes that map down and checks each item, read-only.

- `collect DIR` saves a snapshot: validator-list sites and refresh state (from the node's
  `validator_list_sites` RPC), resolvers, chrony tracking and sources, and for each endpoint
  one DNS lookup, one TCP connect, one TLS handshake (with certificate end date) and one HTTP GET.
- `audit DIR` grades a snapshot offline: PASS / WARN / FAIL / UNKNOWN per check, with the
  threshold used and a "what breaks if this is down" line. Missing data is UNKNOWN, never PASS.

Python 3 standard library only. No address is stored: IP literals become `<ip:CLASS#N>`.

```
python3 dep_probe.py collect snap --vl-cmd "sudo docker exec postfiatd curl -s -m 10 localhost:5005 -d '{\"method\":\"validator_list_sites\"}'"
python3 dep_probe.py audit snap        # exit 0 PASS, 1 WARN, 3 UNKNOWN, 2 FAIL
```

Options: `--endpoints FILE` (JSON list of `{name, role, url, ok_http?, impact?}`, replaces the
built-in Post Fiat testnet list), `--vl-sites-json FILE` (use a saved RPC answer),
`--thresholds FILE` (override any value in `THRESHOLDS`).

| Check | PASS when | WARN | FAIL |
| --- | --- | --- | --- |
| `vlN.refresh` | status `accepted` or `same_sequence`, last refresh under 3 intervals old | 3 or more intervals | 12 or more intervals, or any other status, or no site |
| `dns.resolvers` | 2 or more upstream resolvers | 1 | 0 |
| `time.sync` | leap Normal, offset under 0.1 s, last update under 4,096 s old | offset 0.1 s or more, or old update | offset 1 s or more, or not synchronised |
| `time.sources` | 2 or more reachable sources | 1 | 0 |
| `NAME.dns` | lookup under 500 ms | 500 ms or more | 3,000 ms or more, or lookup error |
| `NAME.connect` | TCP + TLS under 1,500 ms | 1,500 ms or more | 6,000 ms or more, or connect error |
| `NAME.cert` | more than 21 days left | 21 days or less | 7 days or less, or rejected by TLS |
| `NAME.http` | 200-399, or a status listed in `ok_http` | other 4xx | 5xx, or no answer |

Files:

- `dep_probe.py` the tool; `selftest.py` 55 fixture cases + 9 unit checks, each with the full
  expected status map (`selftest_output.txt`); `mutants.py` 20 one-line breakages of the tool
  that the self-test must catch (`mutants_output.txt`).
- `run_live.sh` one read-only run with every command echoed; `crosscheck.sh` repeats the
  measurements with curl, openssl, jq and chronyc only and prints MATCH / MISMATCH.
- `RUNBOOK.md` one page: outage tolerance and operator response per dependency.
- `sample/` a real run: both transcripts, the snapshot with its result, and `FINDINGS.md`.
  `python3 dep_probe.py audit sample/snapshot --out /tmp/x` rebuilds `result.json` byte for byte.

Limits: one measurement per endpoint, from one host, at one moment; it is a reachability
check, not a latency monitor. The validator-list expiry date is not read (it needs the admin
`validators` RPC); the runbook says where to find it. Timings in the cross-check are compared
by side of the WARN line, because they are taken a few seconds later.
