## 11. No address and no secret in this folder

The collector prints a class or a label in place of every address (`host-collect.py`, functions `addr_class` and `run`), never a path of a unix socket, and no process id. The self-test feeds it made-up addresses and checks that none of them, and no unix-socket path, is in what it prints (9 lines "does not appear in the output" in selftest.txt). The commands below were run on the finished folder; their output is pasted.

```
$ grep -cE '[0-9]{1,3}(\.[0-9]{1,3}){3}' sample-run/collect.txt sample-run/side-checks.txt sample-run/collect.err
sample-run/collect.txt:0
sample-run/side-checks.txt:0
sample-run/collect.err:0
$ grep -ohE ' (l|r)=[a-z]+' sample-run/collect.txt | sed 's/peer$/peerN/' | sort | uniq -c      (every local and remote value; digits of peer labels cut)
  48  l=dockerdns
  42  l=loop
 336  l=own
  48  l=wild
  10  r=loop
 336  r=peerN
 128  r=wild
$ grep -cE ':[0-9a-f]*:[0-9a-f]*:' sample-run/collect.txt      (anything shaped like an IPv6 address)
0
$ for every file here except REPORT.md and this section's source file: grep -nE '[0-9]{1,3}(\.[0-9]{1,3}){3}'      (all matches: fixed addresses that every host has, and in one line of mutants.txt a made-up address of the self-test's stand-in machine, which selftest.py builds when it runs)
NOTE.md:47:On a user-defined network Docker gives the container a resolver at 127.0.0.11
NOTE.md:51:listener on 127.0.0.11 with ports chosen by the kernel (`resolver.go` 153, 162),
NOTE.md:73:host's loopback (`127.0.0.1:5005:5005` in a compose file) restricts who can
README.md:49:  resolver's UDP socket and TCP listener on 127.0.0.11 and a netlink socket;
host-collect.py:64:    if a in ("*", "0.0.0.0", "::"):
host-collect.py:66:    if a == "127.0.0.11":
mutants.py:137:    (C, 'if a in ("*", "0.0.0.0", "::"):', 'if a in ("0.0.0.0", "::"):', 0),
mutants.py:138:    (C, 'if a in ("*", "0.0.0.0", "::"):', 'if a in ("*", "::"):', 0),
mutants.py:139:    (C, 'if a in ("*", "0.0.0.0", "::"):', 'if a in ("*", "0.0.0.0"):', 0),
mutants.py:140:    (C, 'if a == "127.0.0.11":', 'if False:', 0),
refs.tsv:37:docker-v29.1.3	moby/moby	daemon/libnetwork/sandbox_dns_unix.go	27	resolverIPSandbox = "127.0.0.11"
sample-run/mutants.txt:115:KILLED     114 host-collect.py: if "%" in a: -> if False:  (1 FAIL lines; first: split_addr: scope is cut: got ('
sample-run/mutants.txt:117:KILLED     116 host-collect.py: if a in ("*", "0.0.0.0", "::"): -> if a in ("0.0.0.0", "::"):  (7 FAIL lines; fir
sample-run/mutants.txt:118:KILLED     117 host-collect.py: if a in ("*", "0.0.0.0", "::"): -> if a in ("*", "::"):  (8 FAIL lines; first: co
sample-run/mutants.txt:119:KILLED     118 host-collect.py: if a in ("*", "0.0.0.0", "::"): -> if a in ("*", "0.0.0.0"):  (4 FAIL lines; firs
sample-run/mutants.txt:120:KILLED     119 host-collect.py: if a == "127.0.0.11": -> if False:  (6 FAIL lines; first: collector line 5: k fam
$ for every file here except REPORT.md: grep -lE 'n[1-9A-HJ-NP-Za-km-z]{40,}|TELEGRAM|bot[0-9]+:|<mail provider>|<two home-folder prefixes>'      (keys, tokens, mail addresses, home folders; files that match. The last three alternatives are written here as placeholders so that this report does not match its own pattern)
files matching: 0
```

The host name, the validator's key and its addresses are in no file. `collect.txt` was not edited after it arrived: its hash is the one the host printed (section 1).
