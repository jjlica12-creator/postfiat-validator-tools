## 6. First and last sample, worked from the raw lines

Printed by a script from collect.txt; the tool's figures for the same samples are the `sum sample=1` and `sum sample=16` lines in section 3.

### First sample (collect.txt line 5, 2026-12-31 00:27:03 UTC)

```
36: cg anon=2125475840 file=278900736 kernel=23793664 shmem=0 file_mapped=12103680 file_dirty=356352 file_writeback=0 inactive_file=267935744 active_file=10964992 workingset_refault_file=1031195 workingset_activate_file=7059 pgscan=3347293 pgsteal=2397870
37: mi MemTotal=3924164 MemFree=137424 MemAvailable=1136184 Buffers=77584 Cached=1037988 SwapCached=190560 Active(file)=149628 Inactive(file)=942536 Dirty=3560 Writeback=0 Mapped=153752 Shmem=2792
38: led 9369094
35: scan unreadable=0 dir_skipped=0
```

- file lines: 29, of which 22 open or mapped in the node and 7 found only in a directory
- held = 3 + 20075 + 111 + 387 + 8 + 251 + 460 + 8 + 0 + 8 + 586 + 20 + 2093 + 0 + 124 + 0 + 2630 + 37 + 479 + 175 + 413 + 58 = 27926 pages
- listed = held + 4 + 1 + 1773 + 1781 + 1745 + 1768 + 28137 = 27926 + 35209 = 63135 pages
- cgroup file cache = (file - shmem) / 4096 = (278900736 - 0) / 4096 = 68091 pages
- host file cache = (Cached + Buffers - Shmem) kB x 1024 / 4096 = (1037988 + 77584 - 2792) / 4 = 278195 pages
- cover_lo = held / cgroup = 27926 / 68091 = 41.0128 %; cover_hi = listed / cgroup = 63135 / 68091 = 92.7215 %
- node_of_host = cgroup / host = 68091 / 278195 = 24.4760 %; cgroup - listed = 4956 pages
- dirty = (file_dirty + file_writeback) / 4096 = (356352 + 0) / 4096 = 87 pages = 0.1278 % of file (68091 pages)

### Last sample (collect.txt line 530, 2026-12-31 00:42:03 UTC)

```
561: cg anon=2127400960 file=279265280 kernel=23822336 shmem=0 file_mapped=12103680 file_dirty=1998848 file_writeback=0 inactive_file=268296192 active_file=10964992 workingset_refault_file=1031195 workingset_activate_file=7059 pgscan=3347293 pgsteal=2397870
562: mi MemTotal=3924164 MemFree=137780 MemAvailable=1142452 Buffers=77584 Cached=1043908 SwapCached=190560 Active(file)=150596 Inactive(file)=947480 Dirty=3240 Writeback=0 Mapped=153700 Shmem=2792
563: led 9369390
560: scan unreadable=0 dir_skipped=0
```

- file lines: 29, of which 22 open or mapped in the node and 7 found only in a directory
- held = 3 + 20830 + 111 + 387 + 8 + 251 + 387 + 8 + 0 + 8 + 2100 + 3 + 2 + 125 + 0 + 0 + 2630 + 37 + 479 + 175 + 413 + 58 = 28015 pages
- listed = held + 4 + 1 + 1773 + 1781 + 1745 + 1768 + 28137 = 28015 + 35209 = 63224 pages
- cgroup file cache = (file - shmem) / 4096 = (279265280 - 0) / 4096 = 68180 pages
- host file cache = (Cached + Buffers - Shmem) kB x 1024 / 4096 = (1043908 + 77584 - 2792) / 4 = 279675 pages
- cover_lo = held / cgroup = 28015 / 68180 = 41.0898 %; cover_hi = listed / cgroup = 63224 / 68180 = 92.7310 %
- node_of_host = cgroup / host = 68180 / 279675 = 24.3783 %; cgroup - listed = 4956 pages
- dirty = (file_dirty + file_writeback) / 4096 = (1998848 + 0) / 4096 = 488 pages = 0.7158 % of file (68180 pages)

### Between them

- elapsed = (1798677723320357013 - 1798676823120571282) / 1e9 = 900.200 s
- ledgers = 9369390 - 9369094 = 296
- cgroup file cache: 68180 - 68091 = +89 pages; listed: 63224 - 63135 = +89 pages; host: 279675 - 278195 = +1480 pages
- workingset_refault_file: 1031195 - 1031195 = 0
