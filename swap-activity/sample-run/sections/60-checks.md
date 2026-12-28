## 6. Check results

Full outputs are the files next to this report.

```
python3 selftest.py        -> checks=237 failed=0   (selftest.txt, one line per check; 237 lines start with ok, 0 with FAIL)
python3 mutants.py         -> mutants=112 killed=112 survived=0 not_found=0 killed_by_crash=0   (mutants.txt)
                              unchanged copy: exit=0 checks=237 failed=0
bash check-refs.sh         -> refs=28 ok=28 failed=0   (check-refs.txt)
bash compare.sh collect.txt-> figures=26 mismatches=0   (compare.txt, section 4)
python3 swapwatch.py       -> overall=OK exit=0   (tool-output.txt, section 3)
```

Missing input grades UNKNOWN: the self-test lines that show it are

```
ok   missing vm.pswpin in last sample grades
ok   missing vm.pswpout in last sample grades
ok   missing pr.majflt in last sample grades
ok   missing cg.workingset_refault_anon in last sample grades
ok   missing psi.mem_some in last sample grades
ok   missing psi.mem_full in last sample grades
ok   missing led.seq in last sample grades
ok   missing mi.SwapFree in last sample grades
ok   missing mi.SwapTotal in last sample grades
ok   missing vm.pswpin in first sample grades
ok   missing vm.pswpout in first sample grades
ok   missing pr.majflt in first sample grades
ok   missing cg.workingset_refault_anon in first sample grades
ok   missing psi.mem_some in first sample grades
ok   missing psi.mem_full in first sample grades
ok   missing led.seq in first sample grades
ok   SwapTotal 0 grades
ok   ledger did not move grades
ok   no swap history grades
ok   no paging history grades
ok   one sample grades
ok   no sample grades
ok   equal sample times grades
ok   empty input
```
