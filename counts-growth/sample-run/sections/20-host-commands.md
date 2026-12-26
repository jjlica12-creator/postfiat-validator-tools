## How the input was taken (read-only)

Claude Code ran these commands under the operator's direction, from the operator's computer
through ssh. `VALIDATOR_HOST` stands for the ssh name of the host. Both scripts print to
standard output only; the files were written on the operator's computer.

**The series** (2026-12-26 16:28:14 to 16:43:15 UTC):

```
ssh VALIDATOR_HOST sh -s -- 16 60 postfiatd < host-series.sh > sample-run/series.jsonl
```

17 lines: one line of container facts from `docker inspect`, then 16 samples. Per sample the
script runs one `docker exec postfiatd curl` to the node's own admin port with
`{"method":"get_counts","params":[{"min_count":0}]}` and one read of `/proc/PID/status`.
First line, as written:

```
{"meta":{"started_at":"2026-12-03T18:14:35.702681874Z","restart_count":0,"samples":16,"gap_s":60}}
```

Start of the first and of the last sample:

```
{"taken_utc":"2026-12-26T16:28:14Z","process_kB":{"VmSize":5590580,"VmHWM":2591968,"VmRSS":1298388,"RssAnon":1286652,"RssFile":11736,"VmData":5284712,"VmSwap":3237576,"Threads":23},"response":{"result":{...
{"taken_utc":"2026-12-26T16:43:15Z","process_kB":{"VmSize":5590580,"VmHWM":2591968,"VmRSS":1300776,"RssAnon":1289040,"RssFile":11736,"VmData":5285440,"VmSwap":3237356,"Threads":23},"response":{"result":{...
```

Two things about this run that the published script no longer does:

- A first series (16:12:31 to 16:27:33 UTC, 16 samples) was thrown away. The node's answer
  ends with a line feed, a carriage return and a line feed, and the first version of the
  script kept part of that, so each sample came out as two lines. I added `tr -d '\r\n'` to
  the script and took the series again. The discarded samples showed the same picture
  (`STValidation` between 11,424 and 24,636) and are not used anywhere in this report. One
  more `get_counts` call was made at about 16:26 UTC to look at the last bytes of the answer.
- The second run ended with exit status 1 although all 17 lines were written: the last test of
  the loop (`[ "$i" -lt "$N" ] && sleep`) is false after the last sample. The published script
  uses `if` there. Its output is the same.

**The sysstat history** (2026-12-26, about 16:12 UTC):

```
ssh VALIDATOR_HOST sh -s < host-sysstat.sh > sample-run/sysstat-memory.txt
```

2,518 lines, 18 blocks (memory and swap for the 9 daily files `sa18` to `sa26`). The script
cuts off the first column of `sadf -d`, the host name. First lines:

```
== sa18 memory
interval;timestamp;kbmemfree;kbavail;kbmemused;%memused;kbbuffers;kbcached;kbcommit;%commit;kbactive;kbinact;kbdirty
600;2026-12-18 00:10:17 UTC;226780;1287948;2224040;56.68;73016;1048360;5675800;46.10;1340712;1837220;772
```

**The Dec 19 answer** was not taken today. It is `rpc-fieldref/samples/get_counts.json` of
this repository, added by commit `3b1983e` on 2026-12-19, copied unchanged (both files have
SHA-256 `72efecbc0111d771fde740f0abefbb06bc5157c9dc660edc2917dcd05e9ea5c9`).

**Looks before the task** (16:09 to 16:12 UTC, to see whether the question was worth asking):
two `get_counts` calls (one with `min_count` 0, one default), one read of `/proc/PID/status`,
`sar -r` on two daily files, `free -m`, and, while choosing a topic, a listing of the log
folder and several counting passes over an older rotated log file. None of their output is
used in this report.

**After the series** (16:45:05 UTC), to confirm the node was not disturbed:

```
sudo docker inspect -f 'StartedAt={{.State.StartedAt}} RestartCount={{.RestartCount}} Status={{.State.Status}}' postfiatd
StartedAt=2026-12-03T18:14:35.702681874Z RestartCount=0 Status=running
```

and the host's own read-only health report (four of its 17 lines):

```
[PASS] restarts                   up 550.5 h since 2026-12-03 18:14 UTC, docker restarts=0
[PASS] server state               proposing for 550.5 h
[PASS] recent errors (1 h)        FTL=0, ERR=0 (+0 peer-connection, +0 missing-node), WRN=1
OVERALL: PASS  (17 pass, 0 warn, 0 fail)
```

Nothing was written, installed, restarted or reconfigured on the host, and no configuration
file, key, token or environment file was read. The published files contain counts, sizes and
times only: no host name, address, key or account.
