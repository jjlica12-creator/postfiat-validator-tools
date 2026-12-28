## 6. Check results

Files in this folder, each ending with the command's exit code.

| Check | Command | Result |
| --- | --- | --- |
| Source references | `bash check-refs.sh` | `refs=64 ok=64 failed=0` (`check-refs.txt`) |
| Self-test | `python3 selftest.py` | `checks=308 passed=308 failed=0` (`selftest.txt`) |
| Error injection | `python3 mutants.py` | `mutants=110 killed=110 survived=0` (`mutants.txt`): 94 in the tool, 16 in the collector; 6 are killed by a stopped self-test, 104 by failed checks |
| awk recount | `bash compare.sh sample-run/collect.txt` | `figures=42 mismatches=0` (`compare.txt`) |
| Tool on the live file | `python3 threadcpu.py sample-run/collect.txt` | `overall OK`, exit 0 (`tool-output.txt`) |
| No restart | `@container before` and `after` lines of `collect.txt`; process start time in every `p` line | same `StartedAt` and `RestartCount=0` before and after; start time 957 in all 16 samples (`check same_process value=yes`) |

The self-test runs the collector on a made-up `/proc` tree (a thread name with
brackets and spaces, a thread without switch counts, a thread without
`schedstat`) with a fixed clock, and compares every output line.
