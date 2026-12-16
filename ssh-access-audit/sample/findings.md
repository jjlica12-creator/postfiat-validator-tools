# Findings: live read-only run, 2026-12-16 16:33 UTC

Host: a Post Fiat testnet validator (postfiatd 1.0.9 in Docker, Ubuntu 24.04), window 168 h.
Result: 10 PASS, 3 WARN, 0 FAIL, 1 UNKNOWN (exit 1). Nothing was changed: container start time,
restart count and process id, the hash of the effective sshd settings and the hash of the ufw
status are identical before and after (`before.txt`, `after.txt`).

1. **Access is key-only and one person's.** 792 accepted logins, all by public key, one user,
   one key, three source addresses. No password login is possible (C02) and none happened (C04).
   782 logins came from one address. The other two sources (8 logins 167 h ago, 2 logins 68 h
   ago) used the same key at times that match the operator's own scheduled work; the operator
   should confirm them.
2. **SSH is open to every address (C14 WARN) and it is scanned all the time.** 6,611 failed
   attempts in 7 days (39.35 per hour) from 837 addresses: 5,124 for user names that do not
   exist and 1,487 for existing ones. None of them got in, and no login source had failures
   before its first login (C09).
3. **Scan bursts already made sshd refuse connections (C10 WARN).** `MaxStartups` (10:30:100)
   was hit 6 times within two minutes on 2026-12-15 and 32 connections were dropped. A
   monitoring job or an operator login in that moment would have been refused. Restricting the
   SSH source would remove findings 2 and 3 together.
4. **root may log in with a key (C01 WARN), but its only key line is a forced command.**
   `permitrootlogin without-password`; root's `authorized_keys` has one line and that line
   carries a forced command, so it does not give a shell. `PermitRootLogin no` would close it.
5. **No list of known keys existed (C06 UNKNOWN).** The second audit in the transcript uses a
   list made from the snapshot itself, which only shows the mechanism; the operator still has to
   check the fingerprint against their own key.
6. **Admin ports are private (C12, C13 PASS).** Only 22 and 2559 listen beyond loopback; RPC,
   WebSocket and gRPC ports listen on loopback only; ufw allows only 22 and 2559.
7. **sudo use is clean (C11 PASS).** 2,922 commands, no refused attempts; two thirds are one
   root job writing a state file.

A defect in the tool was found by this run and fixed before publishing: version 1.0.0 counted
the `drop connection` lines (6), but sshd logs only the first drop of each burst. The real total
is in the `exited MaxStartups throttling … N connections dropped` lines (32). Version 1.0.1 reads
those, with two new fixture cases, exact-count assertions and two new mutants.

No change was made on the host. Changes to sshd or the firewall are the operator's decision.
