## 7. Limits and deviations

- One 15-minute window on one validator on a quiet testnet. The shares and rates are that
  window's, not constants.
- Readings (`rtt`, `lastrcv`, queues) are 16 instants one minute apart. The 23,955 ms is the
  largest seen at those instants, not the longest silence in the window.
- Every limit except the 300 ms is this tool's own choice (NOTE.md section 5).
- Finding 9: connections that live less than a minute are invisible to this method apart from
  their count.
- Labels are per run. `peer14` here is not `peer14` anywhere else, and the report cannot say
  who a peer is. That is intended.
- The ledger number comes from one local `server_info` call per sample. Those calls are TCP
  connections in the same namespace; they add to the namespace's accepted-connection count
  and a few segments each to its totals (inside the 307 of finding 8).
- Each sample took 47 to 54 ms from start to end (socket list, namespace counters, ledger
  call), so the namespace counters are read a few tens of milliseconds after the sockets.
- The task asked for references to "postfiatd socket options". The files read contain one
  `set_option` call (`reuse_address` on the listening socket). NOTE.md says so and names the
  files; libraries underneath were not read.
- During development the first mutation run caught 150 of 157 errors. The 7 it missed led to 6
  added checks, one changed collector test and the removal of one piece of code that could not change any result
  (a duplicate-line counter). The self-test's first run failed 3 of 466 checks, all three
  wrong expectations in the test (two about line positions in the collector's output, one
  that fed the collector a line it does not treat as an error). The published `mutants.txt` and
  `selftest.txt` are the final runs. Of the 155 errors in the final run, 154 are caught by failed
  checks and 1 (number 82) by the self-test stopping with an error.
