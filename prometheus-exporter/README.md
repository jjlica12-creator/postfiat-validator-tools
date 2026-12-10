# prometheus-exporter

`postfiat_metrics.py` is a read-only, one-shot Prometheus exporter for a Post Fiat (`postfiatd`) validator.
`postfiat_alerts.yml` is a matching set of alert rules with numeric warning and critical thresholds.

One run is one scrape. The script calls the node's admin `server_info` and `fee` RPC (through `docker exec <container> curl localhost:5005`, or directly with `--rpc-url`) and the public VHS `/v1/network/validators` list. It then prints Prometheus text format, or writes it atomically to a file for the node_exporter textfile collector.

It never restarts anything, never reads or writes node config files and sends no transactions. The output contains no validator or node public keys, host ids or IPs. The node's own validator key is read from `server_info` only to find its row in VHS. It is never printed.

## Metrics

| Group | Metrics |
| --- | --- |
| Availability | `postfiat_up`, `postfiat_source_up{source=server_info\|fee\|vhs}`, `postfiat_source_error{source,reason}`, `postfiat_build_info{version,network_id}` |
| State | `postfiat_server_state_code` (0 disconnected … 4 full, 5 validating, 6 proposing), `postfiat_server_state_duration_seconds`, `postfiat_full_state_transitions_total`, `postfiat_uptime_seconds` |
| Ledger | `postfiat_validated_ledger_age_seconds`, `postfiat_validated_ledger_seq`, `postfiat_complete_ledgers_count` |
| Peers | `postfiat_peers`, `postfiat_peer_disconnects_total`, `postfiat_peer_disconnects_resources_total` |
| Consensus | `postfiat_last_close_proposers`, `postfiat_last_close_converge_seconds`, `postfiat_validation_quorum`, `postfiat_proposers_over_quorum` |
| Load, fees, queue | `postfiat_load_factor`, `postfiat_io_latency_ms`, `postfiat_jq_trans_overflow_total`, `postfiat_fee_{base,minimum,median,open_ledger}_fee_drops`, `postfiat_fee_open_ledger_level_ratio`, `postfiat_txq_size`, `postfiat_txq_max_size`, `postfiat_txq_fill_ratio`, `postfiat_open_ledger_tx_count`, `postfiat_expected_ledger_size` |
| Validator list | `postfiat_validator_list_active`, `postfiat_validator_list_expiry_seconds` |
| Public VHS | `postfiat_vhs_validator_found`, `postfiat_vhs_agreement_{1h,24h,30day}_ratio`, `postfiat_vhs_missed_{1h,24h,30day}`, `postfiat_vhs_on_unl` |
| Exporter | `postfiat_exporter_info{version}`, `postfiat_exporter_scrape_timestamp_seconds`, `postfiat_exporter_scrape_duration_seconds` |

**Missing data.** Every metric family also gets a `postfiat_metric_available{metric="…"}` series: 1 when it has a value in this scrape, 0 when it doesn't. A missing value is left out. It is never written as 0, so an outage can't look like "0 peers".

## Usage

```bash
# print one scrape (node in Docker container "postfiatd"; needs permission to run docker exec)
python3 postfiat_metrics.py

# node_exporter textfile collector, refreshed every minute from cron
* * * * * root python3 /usr/local/bin/postfiat_metrics.py --out /var/lib/node_exporter/textfile/postfiat.prom

# node without Docker, admin RPC on localhost
python3 postfiat_metrics.py --rpc-url http://127.0.0.1:5005

# other network / no VHS
python3 postfiat_metrics.py --vhs https://vhs.example.org
python3 postfiat_metrics.py --vhs ''

# also save the source JSON (keys, host id and ports removed) for audits
python3 postfiat_metrics.py --out m.prom --dump-raw raw/
```

Environment variables: `PFM_CONTAINER`, `PFM_RPC_URL`, `PFM_VHS`. The script uses Python 3.8+ and the standard library only.

## Alert rules

Load `postfiat_alerts.yml` into Prometheus as a normal rule file. Each rule compares one metric with one number, which makes the rules easy to check offline:

```bash
python3 postfiat_metrics.py --self-test postfiat_alerts.yml          # per rule: synthetic breach fires, healthy value stays quiet, missing series gives NO_DATA
python3 postfiat_metrics.py --backtest postfiat_alerts.yml s1.prom s2.prom ...   # table: every rule x every saved scrape
```

The thresholds assume a testnet validator with a 25-seat UNL, ~3 s ledgers and the default 21 peers:

| Rule | Severity | Condition |
| --- | --- | --- |
| PostfiatRpcDown | critical | `postfiat_up == 0` for 2m |
| PostfiatNotProposing / PostfiatNotSynced | warning / critical | state code < 6 / < 4 for 5m |
| PostfiatValidatedLedgerStale{Warn,Crit} | warning / critical | ledger age > 15 s / > 60 s for 2m |
| PostfiatLowPeers{Warn,Crit} | warning / critical | peers < 10 for 10m / < 5 for 5m |
| PostfiatProposerMarginLow / PostfiatProposersBelowQuorum | warning / critical | proposers − quorum < 3 for 10m / < 0 for 2m |
| PostfiatSlowConvergence | warning | converge time > 6 s for 10m |
| PostfiatLoadFactor{Warn,Crit} | warning / critical | load factor > 2 for 10m / > 10 for 5m |
| PostfiatOpenLedgerFeeEscalated | warning | open-ledger level > 10 × reference for 10m |
| PostfiatTxQueueFilling{Warn,Crit} | warning / critical | queue fill > 50 % for 10m / > 90 % for 5m |
| PostfiatIoLatencyHigh | warning | io latency > 20 ms for 10m |
| PostfiatValidatorListExpiring{Warn,Crit} | warning / critical | list expires in < 30 d / < 7 d |
| PostfiatAgreement1hLow | warning | VHS 1 h agreement < 0.99 for 10m |
| PostfiatAgreement24h{Low,Crit} | warning / critical | VHS 24 h agreement < 0.999 / < 0.99 for 30m |
| PostfiatVhsUnreachable / PostfiatNotInVhs | warning | VHS down / own key not listed, for 30m |

The `--backtest` evaluator handles only this single-comparison subset of PromQL. An alert counts as FIRING when its condition has been true across samples spanning at least `for`. Before that it is PENDING. This is how Prometheus treats `for` when it scrapes at the sample interval. For the full PromQL engine, also run `promtool check rules postfiat_alerts.yml`.

## Exit codes

- Export: 0 = written (a source can still be down; check `postfiat_source_up`). 3 = tool error.
- Backtest: 0 = nothing firing in the last sample, 1 = a warning is firing, 2 = a critical alert is firing.
- Self-test: 0 = pass, 1 = fail.
