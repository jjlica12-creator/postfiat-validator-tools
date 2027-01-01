## 8. Second run at 0.01 s: inputs, every line, tool output, recount

```
local  31240acd8fad90c8e36b518cf8552f3336e26686dcd36135481512c1fea7179d  fast-collect.txt
host_sha256 31240acd8fad90c8e36b518cf8552f3336e26686dcd36135481512c1fea7179d
fast-collect.txt lines: 43
host load before and after:
 16:45:02 up 28 days, 22:30,  1 user,  load average: 0.01, 0.06, 0.10
 16:52:03 up 28 days, 22:37,  2 users,  load average: 0.02, 0.02, 0.07
```

Every line (fast-collect.txt):

```
  1: @begin collector=1 kernel=7.0.0-1018-aws hz=100 poll_ms=10 duration_s=420 every_s=60
  2: @container before StartedAt=2026-12-03T18:14:35.702681874Z RestartCount=0
  3: c t_ns=1798821903078053363 pids=24 peak=40 usage_usec=130809134812 user_usec=103573830444 system_usec=27235304367 pgfault=36618731 pgmajfault=58816 forks=6108574
  4: n t_ns=1798821903078146799 minflt=2018622 cminflt=716 majflt=56604 cmajflt=16 utime=10269513 stime=2691914 cutime=143 cstime=7 threads=23 comm=postfiatd
  5: h t_ns=1798821903078232414 minflt=2106763 cminflt=76366848 majflt=162 cmajflt=1565 utime=128005 stime=153588 cutime=97076 cstime=55797 threads=12 comm=containerd-shim
  6: + t_ns=1798821903078305867 id=1 pid=1320 comm=cron pcomm=postfiatd prel=node argc=1 start=996 up=250023582 pre=1 minflt=16088 cminflt=755543 majflt=1 cmajflt=894 utime=135 stime=404 cutime=12559 cstime=2838
  7: c t_ns=1798821963078224816 pids=24 peak=40 usage_usec=130812474715 user_usec=103576505735 system_usec=27235968980 pgfault=36618749 pgmajfault=58818 forks=6108682
  8: n t_ns=1798821963078353686 minflt=2018638 cminflt=716 majflt=56606 cmajflt=16 utime=10269780 stime=2691980 cutime=143 cstime=7 threads=23 comm=postfiatd
  9: h t_ns=1798821963078456139 minflt=2106779 cminflt=76366848 majflt=162 cmajflt=1565 utime=128007 stime=153592 cutime=97076 cstime=55797 threads=12 comm=containerd-shim
 10: + t_ns=1798821964438200122 id=2 pid=1915328 comm=runc:[2:INIT] pcomm=runc prel=out argc=2 start=250029717 up=250029718 pre=0 minflt=522 cminflt=0 majflt=0 cmajflt=0 utime=0 stime=0 cutime=0 cstime=0
 11: x t_ns=1798821964468073345 id=2 comm=curl argc=11
 12: - t_ns=1798821964478092731 id=2 polls=4 minflt=1223 cminflt=0 majflt=0 cmajflt=0 utime=2 stime=1 cutime=0 cstime=0 read_ns=1798821964468073345
 13: c t_ns=1798822023078208286 pids=24 peak=40 usage_usec=130815802466 user_usec=103579159874 system_usec=27236642592 pgfault=36620178 pgmajfault=58818 forks=6108833
 14: n t_ns=1798822023078342596 minflt=2018655 cminflt=716 majflt=56606 cmajflt=16 utime=10270043 stime=2692046 cutime=143 cstime=7 threads=23 comm=postfiatd
 15: h t_ns=1798822023078426605 minflt=2106856 cminflt=76369534 majflt=162 cmajflt=1565 utime=128010 stime=153596 cutime=97079 cstime=55799 threads=12 comm=containerd-shim
 16: c t_ns=1798822083078217833 pids=24 peak=40 usage_usec=130819172208 user_usec=103581811268 system_usec=27237360939 pgfault=36620190 pgmajfault=58818 forks=6108943
 17: n t_ns=1798822083078360137 minflt=2018667 cminflt=716 majflt=56606 cmajflt=16 utime=10270309 stime=2692118 cutime=143 cstime=7 threads=23 comm=postfiatd
 18: h t_ns=1798822083078428039 minflt=2106872 cminflt=76369534 majflt=162 cmajflt=1565 utime=128013 stime=153600 cutime=97079 cstime=55799 threads=12 comm=containerd-shim
 19: + t_ns=1798822091528195965 id=3 pid=1915623 comm=runc:[2:INIT] pcomm=runc prel=out argc=2 start=250042426 up=250042427 pre=0 minflt=703 cminflt=0 majflt=0 cmajflt=0 utime=0 stime=0 cutime=0 cstime=0
 20: x t_ns=1798822091568069368 id=3 comm=curl argc=11
 21: - t_ns=1798822091588103822 id=3 polls=6 minflt=1627 cminflt=0 majflt=0 cmajflt=0 utime=3 stime=1 cutime=0 cstime=0 read_ns=1798822091578069449
 22: + t_ns=1798822091619477101 id=4 pid=1915666 comm=runc:[2:INIT] pcomm=runc prel=out argc=2 start=250042435 up=250042436 pre=0 minflt=757 cminflt=0 majflt=0 cmajflt=0 utime=0 stime=0 cutime=0 cstime=0
 23: x t_ns=1798822091648068941 id=4 comm=curl argc=9
 24: - t_ns=1798822091658542100 id=4 polls=4 minflt=1475 cminflt=0 majflt=0 cmajflt=0 utime=2 stime=1 cutime=0 cstime=0 read_ns=1798822091648068941
 25: c t_ns=1798822143078241793 pids=24 peak=40 usage_usec=130822344714 user_usec=103584339598 system_usec=27238005115 pgfault=36622538 pgmajfault=58818 forks=6109154
 26: n t_ns=1798822143078385881 minflt=2018688 cminflt=716 majflt=56606 cmajflt=16 utime=10270556 stime=2692180 cutime=143 cstime=7 threads=23 comm=postfiatd
 27: h t_ns=1798822143078460329 minflt=2106971 cminflt=76374827 majflt=162 cmajflt=1565 utime=128017 stime=153603 cutime=97086 cstime=55803 threads=12 comm=containerd-shim
 28: c t_ns=1798822203078293607 pids=24 peak=40 usage_usec=130825533565 user_usec=103586887843 system_usec=27238645722 pgfault=36622572 pgmajfault=58820 forks=6109262
 29: n t_ns=1798822203078459129 minflt=2018720 cminflt=716 majflt=56608 cmajflt=16 utime=10270811 stime=2692244 cutime=143 cstime=7 threads=23 comm=postfiatd
 30: h t_ns=1798822203078559992 minflt=2106987 cminflt=76374827 majflt=162 cmajflt=1565 utime=128020 stime=153607 cutime=97086 cstime=55803 threads=12 comm=containerd-shim
 31: + t_ns=1798822224438033183 id=5 pid=1915950 comm=runc:[2:INIT] pcomm=runc prel=out argc=2 start=250055717 up=250055717 pre=0 minflt=680 cminflt=0 majflt=0 cmajflt=0 utime=0 stime=0 cutime=0 cstime=0
 32: x t_ns=1798822224468262188 id=5 comm=curl argc=11
 33: - t_ns=1798822224478025109 id=5 polls=4 minflt=1452 cminflt=0 majflt=0 cmajflt=0 utime=2 stime=1 cutime=0 cstime=0 read_ns=1798822224468262188
 34: c t_ns=1798822263078471368 pids=24 peak=40 usage_usec=130828848983 user_usec=103589538173 system_usec=27239310809 pgfault=36623794 pgmajfault=58820 forks=6109419
 35: n t_ns=1798822263078598809 minflt=2018749 cminflt=716 majflt=56608 cmajflt=16 utime=10271073 stime=2692310 cutime=143 cstime=7 threads=23 comm=postfiatd
 36: h t_ns=1798822263078668081 minflt=2107059 cminflt=76377506 majflt=162 cmajflt=1565 utime=128022 stime=153611 cutime=97089 cstime=55806 threads=12 comm=containerd-shim
 37: c t_ns=1798822323078179039 pids=24 peak=40 usage_usec=130831965028 user_usec=103592027994 system_usec=27239937033 pgfault=36623814 pgmajfault=58820 forks=6109586
 38: n t_ns=1798822323078301233 minflt=2018769 cminflt=716 majflt=56608 cmajflt=16 utime=10271322 stime=2692372 cutime=143 cstime=7 threads=23 comm=postfiatd
 39: h t_ns=1798822323078428906 minflt=2107075 cminflt=76377506 majflt=162 cmajflt=1565 utime=128025 stime=153615 cutime=97089 cstime=55806 threads=12 comm=containerd-shim
 40: = t_ns=1798822323078568966 id=1 polls=41997 minflt=16088 cminflt=755543 majflt=1 cmajflt=894 utime=135 stime=404 cutime=12559 cstime=2838 read_ns=1798822323078501389
 41: @polls n=41997 max_gap_ms=30 late=2 gone=0 read_errors=0
 42: @container after StartedAt=2026-12-03T18:14:35.702681874Z RestartCount=0
 43: @end
```

Tool output (fast-tool-output.txt):

```
proccensus version=1 hz=100 poll_ms=10
window counters=8 elapsed_s=420.000 polls=41997 max_gap_ms=30 late=2 gone=0 read_errors=0
container before=StartedAt=2026-12-03T18:14:35.702681874Z,RestartCount=0
container after=StartedAt=2026-12-03T18:14:35.702681874Z,RestartCount=0
procs seen=5 pre=1 started=4 ended=4 alive_end=1 unresolved=0 glimpsed=0
proc id=1 comm=cron first=cron pcomm=postfiatd prel=node argc=1 pre=1 end=alive polls=41997 cpu_ticks=0 faults=0 majflt=0 life_lo_ms=- life_hi_ms=-
proc id=2 comm=curl first=runc:[2:INIT] pcomm=runc prel=out argc=2 pre=0 end=ended polls=4 cpu_ticks=3 faults=1223 majflt=0 life_lo_ms=39.9 life_hi_ms=49.9
proc id=3 comm=curl first=runc:[2:INIT] pcomm=runc prel=out argc=2 pre=0 end=ended polls=6 cpu_ticks=4 faults=1627 majflt=0 life_lo_ms=59.9 life_hi_ms=69.9
proc id=4 comm=curl first=runc:[2:INIT] pcomm=runc prel=out argc=2 pre=0 end=ended polls=4 cpu_ticks=3 faults=1475 majflt=0 life_lo_ms=38.6 life_hi_ms=49.1
proc id=5 comm=curl first=runc:[2:INIT] pcomm=runc prel=out argc=2 pre=0 end=ended polls=4 cpu_ticks=3 faults=1452 majflt=0 life_lo_ms=30.2 life_hi_ms=40.0
name comm=cron n=1 pre=1 started=0 ended=0 per_min=0.000 polls_min=41997 polls_max=41997 life_lo_min_ms=- life_hi_med_ms=- life_hi_max_ms=- cpu_ticks=0 faults=0
name comm=curl n=4 pre=0 started=4 ended=4 per_min=0.571 polls_min=4 polls_max=6 life_lo_min_ms=30.2 life_hi_med_ms=49.1 life_hi_max_ms=69.9 cpu_ticks=13 faults=5777
parent prel=node pcomm=postfiatd n=1
parent prel=out pcomm=runc n=4
minute i=1 starts=0 cg_cpu_ms=3339.903 node_cpu_ms=3330.000 started_cpu_ms=0.000 rem_cpu_ms=9.903 cg_faults=18 node_faults=18 started_faults=0 rem_faults=0
minute i=2 starts=1 cg_cpu_ms=3327.751 node_cpu_ms=3290.000 started_cpu_ms=30.000 rem_cpu_ms=7.751 cg_faults=1429 node_faults=17 started_faults=1223 rem_faults=189
minute i=3 starts=0 cg_cpu_ms=3369.742 node_cpu_ms=3380.000 started_cpu_ms=0.000 rem_cpu_ms=-10.258 cg_faults=12 node_faults=12 started_faults=0 rem_faults=0
minute i=4 starts=2 cg_cpu_ms=3172.506 node_cpu_ms=3090.000 started_cpu_ms=70.000 rem_cpu_ms=12.506 cg_faults=2348 node_faults=21 started_faults=3102 rem_faults=-775
minute i=5 starts=0 cg_cpu_ms=3188.851 node_cpu_ms=3190.000 started_cpu_ms=0.000 rem_cpu_ms=-1.149 cg_faults=34 node_faults=34 started_faults=0 rem_faults=0
minute i=6 starts=1 cg_cpu_ms=3315.418 node_cpu_ms=3280.000 started_cpu_ms=30.000 rem_cpu_ms=5.418 cg_faults=1222 node_faults=29 started_faults=1452 rem_faults=-259
minute i=7 starts=0 cg_cpu_ms=3116.045 node_cpu_ms=3110.000 started_cpu_ms=0.000 rem_cpu_ms=6.045 cg_faults=20 node_faults=20 started_faults=0 rem_faults=0
recon what=cpu_ms cgroup=22830.216 node=22670.000 others=130.000 remainder=30.216 remainder_pct=0.13
recon what=faults cgroup=5083 node=151 others=5777 remainder=-845 remainder_pct=-16.62
recon what=majfaults cgroup=4 node=4 others=0 remainder=0
reaped who=shim cpu_ms=220.000 faults=10658
reaped who=node cpu_ms=0.000 faults=0
reaped who=seen cpu_ms=0.000 faults=0
cover out_ended=4 seen_cpu_ms=130.000 seen_faults=5777 shim_cpu_ms=220.000 shim_faults=10658 faults_pct=54.20
bound poll_ms=10 max_gap_ms=30 single_poll=0 smallest_started_faults=1223 quiet_minutes=4 quiet_max_rem_faults=0 quiet_max_rem_cpu_ms=9.903 busy_minutes=3 busy_rem_faults_per_start_min=-387.5 busy_rem_faults_per_start_max=189.0
host forks=1012 pids_min=24 pids_max=24 peak_first=40 peak_last=40 node_threads_min=23 node_threads_max=23
check name=container_unchanged grade=OK detail: StartedAt and RestartCount equal before and after
check name=polling grade=WARN detail: late=2 read_errors=0
check name=resolved grade=OK detail: every process seen has exactly one end line
check name=cpu_recon grade=OK detail: remainder 0.13 % of the cgroup's CPU time
check name=fault_recon grade=WARN detail: remainder -16.62 % of the cgroup's page faults
check name=missed_bound grade=OK detail: no interval without a start has a fault remainder as large as the smallest process seen
check name=shim_cover grade=OK detail: faults of the ended outside-started processes seen do not exceed what the shim collected
check name=pids_peak grade=OK detail: pids.peak did not move
verdict WARN
```

Recount (last line of fast-compare.txt): `figures=66 mismatches=0`
