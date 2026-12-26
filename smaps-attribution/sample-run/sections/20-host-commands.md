## Host commands and their output

Everything below ran over ssh as an administrator on the validator host. `VALIDATOR_HOST` stands
for the host; nothing else is changed in the commands. Claude Code ran them under the
operator's direction.

**Read-only attestation.** The commands read `/proc/PID/smaps` (once per snapshot),
`/proc/PID/smaps_rollup`, `/proc/PID/status`, `/proc/PID/maps` and `/proc/PID/environ` (only
to count variable names; no value is printed), and ran `docker inspect`, `uname`, `nproc`,
`getconf` and `date`. Inside the container one command ran before the task, to learn the C
library: `docker exec postfiatd sh -c 'ldd --version; cat /etc/os-release'`. No file was
written on the host or in the container, nothing was installed, restarted, stopped or
reconfigured, and no key, token or configuration file was read.

**Scoping, 19:24 UTC, before the task was accepted** (one ssh session): `uptime`, `nproc`,
`docker inspect -f '{{.State.Pid}}' postfiatd`, the `docker exec` above, `grep` for library
names in `/proc/PID/maps`, five lines of `/proc/PID/status`, `wc -l /proc/PID/maps`,
`head -25 /proc/PID/smaps_rollup`, and one `awk` count over `/proc/PID/maps`. It told me the
container has glibc 2.39 on Ubuntu 24.04, no other allocator library is mapped, and the map
has 244 lines.

**The two snapshots** (the script is `host-snapshot.sh` in this folder, sent over ssh so
that nothing is stored on the host):

```sh
ssh VALIDATOR_HOST 'bash -s' < host-snapshot.sh > sample-run/snap1.txt    # 19:26:54 UTC
ssh VALIDATOR_HOST 'bash -s' < host-snapshot.sh > sample-run/snap2.txt    # 19:42:40 UTC
```

Both ended with exit status 0 and nothing on standard error. The files are published as they
arrived. Everything each one holds in front of the smaps text:

`sample-run/snap1.txt`

```
#@ meta
utc_start 2026-12-26T19:26:54Z
kernel 7.0.0-1018-aws
cores 2
page_kb 4
malloc_env_vars 0
#@ status_before
Name:	postfiatd
VmPeak:	 5656116 kB
VmSize:	 5590580 kB
VmHWM:	 2591968 kB
VmRSS:	 1322992 kB
RssAnon:	 1311256 kB
RssFile:	   11736 kB
RssShmem:	       0 kB
VmData:	 5339752 kB
VmStk:	     132 kB
VmExe:	   30428 kB
VmLib:	    3716 kB
VmPTE:	    9508 kB
VmSwap:	 3235880 kB
Threads:	23
#@ rollup_before
63fec48e8000-7ffda8a5e000 ---p 00000000 00:00 0                          [rollup]
Rss:             1322992 kB
Pss:             1322658 kB
Pss_Dirty:       1277692 kB
Pss_Anon:        1311256 kB
Pss_File:          11402 kB
Pss_Shmem:             0 kB
Shared_Clean:        660 kB
Shared_Dirty:          0 kB
Private_Clean:     44640 kB
Private_Dirty:   1277692 kB
Referenced:      1269100 kB
Anonymous:       1311256 kB
KSM:                   0 kB
LazyFree:              0 kB
AnonHugePages:     32768 kB
ShmemPmdMapped:        0 kB
FilePmdMapped:         0 kB
Shared_Hugetlb:        0 kB
Private_Hugetlb:       0 kB
Swap:            3235880 kB
SwapPss:         3235880 kB
Locked:                0 kB
#@ rollup_after
63fec48e8000-7ffda8a5e000 ---p 00000000 00:00 0                          [rollup]
Rss:             1322992 kB
Pss:             1322658 kB
Pss_Dirty:       1277692 kB
Pss_Anon:        1311256 kB
Pss_File:          11402 kB
Pss_Shmem:             0 kB
Shared_Clean:        660 kB
Shared_Dirty:          0 kB
Private_Clean:     44640 kB
Private_Dirty:   1277692 kB
Referenced:      1269100 kB
Anonymous:       1311256 kB
KSM:                   0 kB
LazyFree:              0 kB
AnonHugePages:     32768 kB
ShmemPmdMapped:        0 kB
FilePmdMapped:         0 kB
Shared_Hugetlb:        0 kB
Private_Hugetlb:       0 kB
Swap:            3235880 kB
SwapPss:         3235880 kB
Locked:                0 kB
#@ status_after
Name:	postfiatd
VmPeak:	 5656116 kB
VmSize:	 5590580 kB
VmHWM:	 2591968 kB
VmRSS:	 1322992 kB
RssAnon:	 1311256 kB
RssFile:	   11736 kB
RssShmem:	       0 kB
VmData:	 5339752 kB
VmStk:	     132 kB
VmExe:	   30428 kB
VmLib:	    3716 kB
VmPTE:	    9508 kB
VmSwap:	 3235880 kB
Threads:	23
#@ smaps_sha256
a460d23cf3a553b4e79f627bf4b514d277bdcb2af816a12cb4dd6b0f4e66d777
#@ smaps_lines
6344
#@ utc_end
2026-12-26T19:26:54Z
```

`sample-run/snap2.txt`

```
#@ meta
utc_start 2026-12-26T19:42:40Z
kernel 7.0.0-1018-aws
cores 2
page_kb 4
malloc_env_vars 0
#@ status_before
Name:	postfiatd
VmPeak:	 5721652 kB
VmSize:	 5590580 kB
VmHWM:	 2591968 kB
VmRSS:	 1324744 kB
RssAnon:	 1313008 kB
RssFile:	   11736 kB
RssShmem:	       0 kB
VmData:	 5341192 kB
VmStk:	     132 kB
VmExe:	   30428 kB
VmLib:	    3716 kB
VmPTE:	    9512 kB
VmSwap:	 3235792 kB
Threads:	23
#@ rollup_before
63fec48e8000-7ffda8a5e000 ---p 00000000 00:00 0                          [rollup]
Rss:             1324744 kB
Pss:             1324410 kB
Pss_Dirty:       1279412 kB
Pss_Anon:        1313008 kB
Pss_File:          11402 kB
Pss_Shmem:             0 kB
Shared_Clean:        660 kB
Shared_Dirty:          0 kB
Private_Clean:     44672 kB
Private_Dirty:   1279412 kB
Referenced:      1271000 kB
Anonymous:       1313008 kB
KSM:                   0 kB
LazyFree:              0 kB
AnonHugePages:     32768 kB
ShmemPmdMapped:        0 kB
FilePmdMapped:         0 kB
Shared_Hugetlb:        0 kB
Private_Hugetlb:       0 kB
Swap:            3235792 kB
SwapPss:         3235792 kB
Locked:                0 kB
#@ rollup_after
63fec48e8000-7ffda8a5e000 ---p 00000000 00:00 0                          [rollup]
Rss:             1324744 kB
Pss:             1324410 kB
Pss_Dirty:       1279412 kB
Pss_Anon:        1313008 kB
Pss_File:          11402 kB
Pss_Shmem:             0 kB
Shared_Clean:        660 kB
Shared_Dirty:          0 kB
Private_Clean:     44672 kB
Private_Dirty:   1279412 kB
Referenced:      1271000 kB
Anonymous:       1313008 kB
KSM:                   0 kB
LazyFree:              0 kB
AnonHugePages:     32768 kB
ShmemPmdMapped:        0 kB
FilePmdMapped:         0 kB
Shared_Hugetlb:        0 kB
Private_Hugetlb:       0 kB
Swap:            3235792 kB
SwapPss:         3235792 kB
Locked:                0 kB
#@ status_after
Name:	postfiatd
VmPeak:	 5721652 kB
VmSize:	 5590580 kB
VmHWM:	 2591968 kB
VmRSS:	 1324744 kB
RssAnon:	 1313008 kB
RssFile:	   11736 kB
RssShmem:	       0 kB
VmData:	 5341192 kB
VmStk:	     132 kB
VmExe:	   30428 kB
VmLib:	    3716 kB
VmPTE:	    9512 kB
VmSwap:	 3235792 kB
Threads:	23
#@ smaps_sha256
6d8bbf2d09533e04103dfb209a1c2716af7422697ff8463752424844351e909c
#@ smaps_lines
6344
#@ utc_end
2026-12-26T19:42:41Z
```

**Search of the node's source** for allocator tuning (on the workstation, in a copy of the
v1.0.9 source tree fetched from GitHub and deleted afterwards):

```sh
grep -rn -E 'malloc_trim|mallopt|M_ARENA_MAX|MALLOC_ARENA|M_TRIM_THRESHOLD|M_MMAP_THRESHOLD' . \
    --include='*.cpp' --include='*.h' --include='*.hpp' --include='*.ipp' --include='*.c' \
    --include='*.cmake' --include='CMakeLists.txt' --include='Dockerfile' --include='*.sh' \
    --include='*.py' --include='*.cfg'
```

It printed nothing.

**Validator health** (`postfiat-health-report`, read-only) at 19:23 UTC, before the first
snapshot: OVERALL PASS, 17 pass, 0 warn, 0 fail; state proposing, 21 peers, validated ledger
2 s old. The run after the second snapshot is in the checks section.
