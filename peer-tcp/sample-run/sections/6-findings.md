## 6. Findings of this run

All figures are from section 3; the arithmetic for the totals is in section 5.

1. **21 peer connections, all 21 present in every one of the 16 samples.** None opened, none
   closed, no counter went down. 11 were accepted (inbound), 10 were opened by the node, to 21
   different peer addresses.
2. **Traffic: 123,953,271 bytes sent and 127,610,153 received in 900.802 s over 297 validated
   ledgers**, which is 417,351.1 bytes sent and 429,663.8 received per ledger, about 1.10 and
   1.13 Mbit/s, or about 11.89 and 12.24 GB a day at this rate (payload bytes, TCP and IP
   headers not counted).
3. **The node sends almost the same amount to every peer**: each connection got between 4.44 %
   and 4.99 % of the bytes sent (18,541.9 to 20,827.7 bytes per ledger). Ten connections carry
   half of all traffic; the largest carries 5.66 %. No single peer carries the traffic.
4. **What peers send back differs more**: 3.82 % to 6.45 % of the bytes received for 20
   connections, and **0.05 % for one (`peer14`): 60,184 bytes in 15 minutes** against 6,107,521
   sent to it. That peer is the `silence` WARN: at one sample 23,955 ms had passed since data
   last arrived from it (23,151 ms at the first sample). Its link is fine (RTT 24 to 29 ms, no
   retransmission in the window, everything sent was acknowledged). It takes the node's
   traffic and sends very little. What kind of node it is cannot be read from TCP.
5. **Retransmission is negligible: 9,241 of 123,953,271 bytes, 0.007 %.** It happened on 3 of
   21 connections; the worst is `peer10` with 7,961 bytes in 12 segments (0.129 %), which also
   shows the widest RTT range (41 to 123 ms) and the lowest received share after `peer14`.
6. **One connection is "high latency" by the node's own 300 ms limit**: `peer03`, median RTT
   316.593 ms (lowest 301.161, `minrtt` 291.743; my reading: the path itself takes about 290 ms,
   it is not a queue building up). Three more have a median of 100 ms or more (107.5, 190.3, 207.4 ms). The
   median over all 21 medians is 45.3 ms, the lowest 20.3 ms. On the two slowest connections
   unacknowledged data (`Send-Q` above zero) was seen in all 16 samples.
7. **Nothing held the sender back**: `rwnd_limited` and `sndbuf_limited` did not move on any
   connection (0.00 % everywhere; the two checks name `peer21` only because a tie is settled by
   label). Unread received data was seen once, on one connection, in one sample.
8. **Cross-check with the namespace's own counters:** the namespace sent 368,780 segments, the
   21 connections account for 368,473 of them (99.92 %); the namespace counts 15 retransmitted
   segments and the connections sum to 15 (2 + 1 + 12). The interface sent 148,341,427 bytes in
   368,433 packets: 24,388,156 bytes more than the TCP payload, 66.2 bytes a packet, which
   matches Ethernet, IP and TCP headers with timestamps (14 + 20 + 32 = 66).
9. **Open, not measured:** in the window the namespace counted 35 accepted and 26 opened
   connections and 10 failed attempts, none of which ever appeared in a sample. 15 of the 35
   would be this collector's own ledger-number calls (one per sample; the call of the last
   sample comes after its counter reading; not verified separately). The other short connections
   were not identified: they opened and closed between two readings. Together they account for
   the 307 segments (0.08 %) the sampled connections do not explain. Sampling once a minute
   cannot say more; section 7.

Verdict of the tool: **WARN** (11 OK, 2 WARN: `silence` and `high_latency`; nothing FAIL or
UNKNOWN). Both warnings describe single peers, not this validator's host or link.
