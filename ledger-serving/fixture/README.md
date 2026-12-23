# Fixture

`fixture.log` is a hand-built log of 160 lines. Each case below exercises one branch of
`ledgerserving.py`; the expected results in `selftest.py` were worked out by hand from this list.

| Lines | Case |
| --- | --- |
| 1-2 | two requests from peer `[007]` in one second; the second returns 0 nodes (empty) |
| 3 | a line of another partition (ignored) |
| 4-6 | three requests in one second from two peers; replies of 8192 and 12287 nodes (soft cap) |
| 7 | time without a fraction; depth 0; reply of 12288 nodes (hard cap, largest reply) |
| 8 | depth 5 (counted as `depth_other` in the CSV); 8191 nodes (just under the soft cap) |
| 9, 11, 12 | exception lines: `AS node`; `TX node, no hash specified` with a reason without a colon; `TS candidate` |
| 10 | an empty reply after an exception |
| 13-15 | `getNodeFat returns false`, `Unable to find map`, `Invalid ledger info type` (ERR) |
| 16-17 | `Large send queue` and `Too busy` (DBG); peer 44 appears only here |
| 18-19 | trace messages of the same function (counted as other) |
| 20, 21, 23 | malformed: no timestamp; unknown month; wrong partition |
| 22 | request text with trailing words (other) |
| 24 | a line with the earliest time, placed late in the file |
| 25 | a line ending in CR LF |
| 26 | next day, hour 00 |
| 27-77 | 51 requests from peer 90001 in one second |
| 78 | empty line |
| 79-160 | peer 90002: bursts of 5, 6, 10, 11 and 50 requests in one second each (band edges) |

Totals: 144 requests, 160 node IDs asked, 41,161 nodes returned, 6 peers, 6 failed lookups,
2 refused, 3 malformed, 3 other, 2 ignored.
