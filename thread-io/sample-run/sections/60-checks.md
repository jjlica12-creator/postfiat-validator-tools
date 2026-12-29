## 6. Checks

The last line of each output file in this folder, copied by the commands that built this report:

| Check | Command | Last line | File |
| --- | --- | --- | --- |
| Self-test | `python3 selftest.py` | `checks=279 passed=279 failed=0` | `selftest.txt` |
| Error injection | `python3 mutants.py` | `mutants=143 killed=143 survived=0` | `mutants.txt` |
| References | `bash check-refs.sh` | `refs=69 ok=69 failed=0` | `check-refs.txt` |
| Tool against awk on this run | `bash compare.sh sample-run/collect.txt` | `figures=87 mismatches=0` | `compare.txt` |

- The self-test has 18 checks that run the collector itself on a made-up
  `/proc` tree; the rest test the tool on `fixtures/base.txt` and on small
  changes to it (counter resets, a thread that appears, exits, is missed once
  or is seen only once, a reused thread id, unreadable and missing lines, an
  incomplete run, a restarted container).
- Error injection: 119 faults in `threadio.py` and 24 in `host-collect.sh`.
  5 of the faults are caught because the self-test stops with an error
  instead of printing a wrong value; `mutants.txt` marks them.
- The awk recount shares no code with the tool. It recounts the window, the
  seven process and seven thread-sum figures, both ends of the exited total,
  its growth, the lifecycle counts and each thread's `write_bytes` and `wchar`.
- `tool-output.txt` is the tool's output on `collect.txt`, the same text as
  section 3.
