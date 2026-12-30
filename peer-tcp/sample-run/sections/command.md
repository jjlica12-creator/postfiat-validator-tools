## 2. How the run was made

One collection, on 2026-12-30 from 15:10:08 to 15:25:09 UTC, on a Post Fiat testnet validator
(postfiatd 1.0.9 in Docker, 2 CPUs, kernel 7.0.0-1018-aws, `ss` from iproute2 6.1.0). Run from
a workstation; the collector's text went to the workstation and nothing was written on the host:

```
ssh HOST 'sudo bash -s 16 60' < host-collect.sh > collect.txt 2> collect.err
```

`host_sha256` in section 1 is the hash the host computed over what it sent; `local` is the hash
of the file that arrived. They are equal.

The collector that ran has SHA-256 `3abfb1bb52708322840df52043f8b45a53e4f6ad061a3155a44e083f73213ced`,
recorded before the run. It is the `host-collect.sh` in this folder, unchanged since (compare
with the hash in section 1 and in `SHA256SUMS`).

Before the collection, the same `nsenter ... ss -Htin state established` command was run once
by hand at about 15:07:45 UTC to see whether the host has the tools and what the output looks
like (two socket lines were looked at with the addresses masked, plus the list of listening
ports). That probe is not part of the data. The collector itself was tried only on a made-up
input tree on the workstation before its one live run.

The validator was not restarted or reconfigured: `StartedAt` and `RestartCount` are the same
before and after (section 1). The validator key is left out of this report; no address is in
`collect.txt` (count in the check results at the end).

Claude Code (an AI coding agent) wrote the tools and this report and ran the collection, under
the direction of the validator's operator.
