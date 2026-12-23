# Fixture

`fixture.log` is a hand-built log of 40 lines (3,992 bytes) with one case per branch of the parser.
It holds no real log lines. Node keys, accounts and IP addresses are not in the file; the self-test
builds lines of those shapes at run time.

| Lines | Case |
| --- | --- |
| 1-2 | text and a blank line before the first entry (counted apart, as "before the first entry") |
| 3-4 | two entries of one message family (`Ledger <N> closed in <N>s`), one with a dotted number |
| 5 | timestamp without a fraction |
| 6-8 | entry with an empty message, followed by a text line and a blank line that belong to it |
| 9 | hex string, an 8-digit number (a number, not hex) and a 7-character hex-like word (kept) |
| 10 | line ending in CR LF; last entry of hour 10 |
| 11 | first entry of hour 11 |
| 12-17 | not entries: unknown month, day 32, day 0, hour 24, minute 60, second 61 (counted with line 11) |
| 18 | second 60 is accepted; partition name with `_` and `.`; severity DBG |
| 19-22 | not entries: lower-case severity, no partition, leading space, no `UTC` (counted with line 18) |
| 23 | unknown severity code `XYZ` (an entry, and counted as unknown) |
| 24 | a byte that is not valid UTF-8 |
| 25 | tabs and repeated spaces |
| 26 | negative numbers after a space, `(`, `=`; a dash between two numbers stays |
| 27 | a link |
| 28-29 | message of 81 characters (cut, `...` added) and of 80 characters (kept) |
| 30 | an entry out of time order (09:59:58), which becomes the first entry and its own hour |
| 31 | base58-like text of 30 characters (replaced) and of 29 (kept) |
| 32-34 | three free-space lines with the values seen on a real node, 10.004 s and 10.396 s apart |
| 35 | free-space line whose pages x page size does not equal the free space; 10.55 s after line 34 |
| 36 | free-space line with the size the node prints when it cannot read the file size |
| 37 | free-space line below 512 MB |
| 38 | free-space line whose file size is not a whole number of pages |
| 39 | a line that starts like a free-space line but does not parse |
| 40 | severity FTL; last line of the file, without a final newline |
