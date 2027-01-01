## 2. How the runs were made

Both runs used the same `host-collect.py` (SHA-256 in section 1), sent over ssh to a Post Fiat testnet validator (postfiatd 1.0.9 in Docker, kernel 7.0.0-1018-aws, 2 CPUs) and run there as root with nothing written on the host:

```
ssh HOST 'sudo python3 - 900 0.1 60'  < host-collect.py > collect.txt      2> collect.err        # main run, 2027-01-01 16:29:29 to 16:44:29 UTC
ssh HOST 'sudo python3 - 420 0.01 60' < host-collect.py > fast-collect.txt 2> fast-collect.err   # second run, 16:45:03 to 16:52:03 UTC
```

The collector was hashed before the main run and not changed afterwards. The second run was wrapped in two `uptime` calls (`fast-host-load.txt`); those two lines were cut from the front and the end of its output, after which the file's hash equals the one the host printed (section 8). No restart, no configuration change, no install. Sanitizing: the collector prints no argument, address, host name, key or path, so the files are published as the host printed them; the ssh host name is replaced by `HOST` above.

An earlier start of the main run was stopped after a few seconds, before any of it was used: the collector then lacked the counters on the first-sighting line, which a process that is already there at the start needs. That is the only change made to the collector after it first ran on the host, and it was made before the run published here.
