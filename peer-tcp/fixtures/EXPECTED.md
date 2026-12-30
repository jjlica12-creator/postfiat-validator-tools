# fixtures/base.txt worked by hand

Four samples at 0, 60.25, 120.5 and 180.75 s, so the window is **180.750 s**. Ledgers 1000 to
1060: **60**. The expected output lines in `selftest.py` (`BASE_WANT`) were typed from this
working, not copied from the tool.

## Connections

| id (peer:peer port/local port) | direction | samples | status | why it is in the fixture |
| --- | --- | --- | --- | --- |
| peer01:2559/40001 | out | 1-4 | stable | the large one; acknowledged bytes differ from sent bytes; window-limited time |
| peer02:51000/2559 | in | 1-4 | stable | no retransmission field at all (zero is not printed); high RTT; long silence in sample 1; buffer-limited time |
| peer03:2559/40002 | out | 1-2 | closed | heavy retransmission; span is 60.25 s, not the window |
| peer04:52000/2559 | in | 3-4 | opened | first line has no `bytes_sent`, `segs_out` or `busy` (all zero) |
| peer05:2559/40003 | out | 1-4 | stable | 90 bytes sent, half of them retransmitted: too little to be graded alone |
| self02:33000/5005 | other | 2 | brief | a local RPC connection: not a peer, seen once, no figures |

## Changes, last sample minus first sample of each connection

| id | sent | acked | received | retrans bytes | retrans segs | segs out |
| --- | --- | --- | --- | --- | --- | --- |
| peer01 | 1,600,000 - 1,000,000 = 600,000 | 1,598,500 - 999,000 = 599,500 | 2,900,000 - 2,000,000 = 900,000 | 4,000 - 1,000 = 3,000 | 13 - 10 = 3 | 1,500 - 1,000 = 500 |
| peer02 | 700,000 - 500,000 = 200,000 | 200,000 | 400,000 - 100,000 = 300,000 | 0 | 0 | 2,300 - 2,000 = 300 |
| peer03 | 250,000 - 50,000 = 200,000 | 238,000 - 50,000 = 188,000 | 110,000 - 10,000 = 100,000 | 12,000 - 0 = 12,000 | 8 - 0 = 8 | 110 - 10 = 100 |
| peer04 | 80,000 - 0 = 80,000 | 80,000 | 25,000 - 5,000 = 20,000 | 0 | 0 | 80 - 0 = 80 |
| peer05 | 1,090 - 1,000 = 90 | 90 | 510 - 500 = 10 | 45 - 0 = 45 | 1 - 0 = 1 | 7 - 5 = 2 |

Totals over the five peer connections: sent 600,000 + 200,000 + 200,000 + 80,000 + 90 =
**1,080,090**; received 900,000 + 300,000 + 100,000 + 20,000 + 10 = **1,320,010**;
retransmitted 3,000 + 12,000 + 45 = **15,045**, which is 15,045 / 1,080,090 = **1.393 %** (WARN).

Per ledger: 1,080,090 / 60 = **18,001.5**; 1,320,010 / 60 = 22,000.17 = **22,000.2**.
Bits per second: 8,640,720 / 180.75 = 47,804.8 = **47,805**; 10,560,080 / 180.75 = 58,423.7 = **58,424**.

Inbound (peer02, peer04): sent 280,000 = **25.92 %**, received 320,000 = **24.24 %**.
Outbound (peer01, peer03, peer05): sent 800,090 = **74.08 %**, received 1,000,010 = **75.76 %**.

Shares of sent / received: peer01 55.55 / 68.18; peer02 18.52 / 22.73; peer03 18.52 / 7.58;
peer04 7.41 / 1.52; peer05 0.01 / 0.00.

Concentration, by sent plus received: peer01 1,500,000 of 2,400,100 = **62.50 %**; one
connection already carries half.

Retransmission share per connection: peer01 3,000 / 600,000 = 0.500; peer02 0; peer03
12,000 / 200,000 = **6.000** (FAIL, the worst among those that sent 100,000 bytes or more);
peer04 0; peer05 45 / 90 = 50.000 (not graded alone: 90 bytes).

## Readings

| id | RTT samples | min / median / max | lowest minrtt | largest lastrcv |
| --- | --- | --- | --- | --- |
| peer01 | 20, 22, 30, 24 | 20 / (22 + 24) / 2 = 23 / 30 | 18.25 | 250 |
| peer02 | 310, 320, 305, 330 | 305 / (310 + 320) / 2 = 315 / 330 | 290 | 16,000 (WARN: 15,000 or more) |
| peer03 | 40, 44 | 40 / 42 / 44 | 35 | 300 |
| peer04 | 55, 65 | 55 / 60 / 65 | 50 | 400 |
| peer05 | 100 four times | 100 / 100 / 100 | 99 | 14,999 (one below the limit) |

One connection has a median RTT of 300 ms or more (peer02): `high_latency` WARN.

## Time shares

| id | span | busy | window-limited | buffer-limited |
| --- | --- | --- | --- | --- |
| peer01 | 180,750 ms | (100,375 - 10,000) / 180,750 = 50.00 % | 3,615 / 180,750 = 2.00 % (WARN) | 0 |
| peer02 | 180,750 ms | 18,075 / 180,750 = 10.00 % | 0 | 723 / 180,750 = 0.40 % |
| peer03 | 60,250 ms | 12,050 / 60,250 = 20.00 % | 0 | 0 |
| peer04 | 60,250 ms | 6,025 / 60,250 = 10.00 % | 0 | 0 |
| peer05 | 180,750 ms | 0 | 0 | 0 |

peer01 has unread data in 1 of 4 samples and unacknowledged data in 2 of 4: no connection has
unread data in every sample.

## Namespace cross-check

`OutSegs` 61,000 - 60,000 = 1,000; `RetransSegs` 720 - 700 = 20 (2.000 %); `InSegs` 1,200;
`PassiveOpens` 2; `AttemptFails` 1; `EstabResets` 1; `ActiveOpens` 0.
Sampled connections: segments 500 + 300 + 100 + 80 + 2 = **982**, which is **98.20 %** of 1,000;
retransmitted segments 3 + 8 + 1 = **12** of the namespace's 20.
Interface eth0: sent 1,150,000 bytes in 1,000 packets, received 1,400,000 in 1,200.

## Checks

input OK (4/4), container OK, ledgers OK (60), counter_resets OK (0), retrans_total WARN
(1.393), retrans_worst FAIL (6.000, peer03), silence WARN (16,000, peer02), peer_window WARN
(2.00, peer01), send_buffer OK (0.40, peer02), unread_data OK (0), churn OK (1 closed),
high_latency WARN (1), coverage OK (98.20). Eight OK, four WARN, one FAIL: verdict **FAIL**.
