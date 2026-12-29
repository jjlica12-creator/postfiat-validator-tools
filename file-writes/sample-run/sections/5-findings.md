## 5. Findings (one testnet validator, postfiatd 1.0.9, 902.414 s, 299 ledgers)

Every figure is from section 3 or from `collect.txt`; where a sentence is an
estimate or a reading of the source it says so.

1. **Growth explains 41.51 % of the writing.** The process dirtied
   34,906,112 bytes of file pages (`write_bytes`; 116,742.8 per ledger, about
   3.34 GB a day at this rate). The files it had open grew by 14,489,374 bytes
   in total. The other 20,416,738 bytes (58.49 %) changed files without making
   them longer.
2. **Where the growth is:** node store data files 6,136,722 bytes (42.35 % of
   growth), the two SQLite WAL files 4,746,304 (32.76 %), `debug.log`
   3,176,268 (21.92 %), node store key files 430,080 (2.97 %). The five SQLite
   database files, the two `-shm` files and the three `nudb.log` files did not
   change size in any sample.
3. **`debug.log` is the one file whose position can be used:** position and
   size were equal in all 16 samples and both rose by 3,176,268 bytes
   (10,623.0 per ledger, about 304 MB a day).
4. **Both WAL files were cut to exactly 1,582,080 bytes once**, the
   `journal_size_limit` in the source: `transaction.db-wal` from 4,058,232
   between samples 2 and 3, `ledger.db-wal` from 4,004,672 between samples 4
   and 5. After the cut each stayed at 1,582,080 for several samples
   (transaction: samples 3 to 7, ledger: 5 to 10) and then grew again. That
   flat stretch is the WAL being rewritten from its start: writing that the
   size cannot show. Every other WAL size seen is 32 bytes plus a whole number
   of 4,120-byte frames (416 to 985 frames), which confirms the 4096-byte page
   size from outside; 1,582,080 itself is not a whole number of frames,
   because the limit is in bytes.
5. **A node store rotation fell between samples 3 and 4** (15:08:49 to
   15:09:49 UTC). The store `postfiatdb.b3fe` (8,534,484 + 507,904 bytes) was
   closed, `postfiatdb.19a5` was opened, and in that one minute the store
   `postfiatdb.cecb` gained 3,109,138 bytes of data and 344,064 of key file
   and then did not change again. This fits the source: state is copied into
   the writable store, which then becomes the archive. `write_bytes` for that
   minute was 7,155,712 against 1,728,512 to 2,445,312 in the other fourteen.
6. **Disk space moved much less than growth suggests.** The tool's net change
   for files it saw is +9,590,630 bytes, but the closed store's 9,042,388
   bytes are deleted by the rotation (the tool does not follow files after
   they are closed), which leaves about +548,242 bytes, and the log's share of
   that is given back at the next log rotation.
7. **`write_bytes` was larger than `wchar`** (106.44 %): more bytes of pages
   were dirtied than were passed to all write calls, network sends included.
   Page rounding and memory-mapped writing (the `-shm` files) can do that; the
   run does not say how much each contributes.
8. **Not split by this method:** the 58.49 % that is not growth. From the
   source it is SQLite checkpoints rewriting database pages, the WAL restarts
   of finding 4, node store key buckets rewritten in place, the `nudb.log`
   file filled and cut back inside each commit, and page rounding. Sampling
   file sizes cannot give a figure for each.
9. **Open descriptors:** 52 in the first and the last sample: 17 on files
   (16 regular files and `/dev/null`), 26 sockets, 4 pipes, 5 anonymous inodes.
