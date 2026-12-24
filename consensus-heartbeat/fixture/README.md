# Fixture

Hand-made heartbeat lines for `selftest.py`. The clause texts are copied from the
`v1.0.9` source (see `../refs.tsv`); the numbers are invented so that every pair
of similar fields differs somewhere. Hashes are 64 times one letter. These are
not lines from a node.

| File | Lines | What it holds |
| --- | --- | --- |
| `normal.log` | 28 | 3 lines that are not heartbeats (one `onAccept` line, one empty, one `CCTime` line), 2 heartbeat lines that cannot be read (duration with one decimal; month `Foo`), and 23 heartbeats: five rounds from close to acceptance and a sixth that is closed but not accepted. Between them the rounds use all six close reasons (twice kept open by "no transactions"/minimum rules, once closed by the idle rule), a heartbeat in the accepted phase, disputes, a position change, "no consensus", waiting for close time, "Not reached", "Too fast", pausing, a stalled round, an expired round and a "moved on" round. The gap from 11:00:13 to 12:00:00 is one late heartbeat. |
| `normal-crlf.log` | 28 | The same lines with CRLF line ends; the report must be identical. |
| `modes.log` | 8 | Both DISCONNECTED texts, CONNECTED, modes `connected`, `syncing, changing to tracking` and `full`; the wrong-ledger texts including a round restarted inside one line (two `timerEntry` clauses); a round closed twice without acceptance; the two "nobody shares our position" texts. |
| `timer.log` | 9 | Gaps of 1000, 1499 (1499.499999 ms), 1500 (1500.000001 ms), 2600 and 3500 ms, a line earlier than the one before, a 0.4 ms gap, and a jump over a year end to 29 February 2028; durations of 9, 10 and 1234 ms. |
| `unknown.log` | 3 | Text the catalogue does not know, in the middle of a line and at its end, and an open-phase heartbeat with no reason clause. |
