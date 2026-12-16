# SSH access audit: operator runbook

Run weekly and after any change to keys, users, sshd or the firewall:
`./run_live.sh postfiatd 168`. It only reads. Nothing here needs a validator restart.
Changing sshd or firewall settings can lock you out: keep a second session open while you
test a change, and use the cloud console as the way back in.

| Result | What it means | What to do |
| --- | --- | --- |
| C01 FAIL | root can log in with a password | Set `PermitRootLogin no` (or `prohibit-password` at least), reload sshd, re-run. Do it today. |
| C01 WARN | root can log in with a key | Check root's `authorized_keys`. If every line is a forced command or the file is empty, the risk is low; `PermitRootLogin no` removes it. |
| C02 FAIL / WARN | password or keyboard-interactive login is on | Confirm your key login works, then set `PasswordAuthentication no` and `KbdInteractiveAuthentication no`. |
| C03 WARN | many key or password guesses per connection | Lower `MaxAuthTries` (4 to 6). |
| C04 FAIL | someone logged in with a password | Treat as an incident: find the user and source with `audit --no-redact`, rotate that password, review their sudo commands (C11), then fix C02. |
| C05 WARN | a login used a key that is no longer authorized | Normal after you removed a key during the window. If you did not, find out who changed `authorized_keys`. |
| C06 FAIL | a key is authorized or was used that is not on your list | If it is yours, add it to `known_keys`. If not, remove it from `authorized_keys`, then review logins and sudo use by that key. |
| C06 UNKNOWN | no `known_keys` list | Run `known-keys`, check every fingerprint against your own keys (`ssh-keygen -lf ~/.ssh/id_*.pub`), save the list as the config. |
| C07 WARN | a login came from an address not seen earlier in the window | Match the time to your own work (travel, new network, a new automation host). Add stable ranges to `known_sources`. Unknown source with your key: rotate the key. |
| C08 WARN | far more failed attempts than usual | Background scanning is normal on an open port; a jump means a targeted run. Restrict the SSH source (C14). |
| C09 WARN | a source failed several times, then got in | Could be your own client offering wrong keys first. If not yours, treat as C04. |
| C10 WARN | sshd dropped connections at `MaxStartups` | During a scan burst your own login, or a monitoring job that uses SSH, can be refused. Restrict the SSH source (C14); raising `MaxStartups` only moves the limit. |
| C11 FAIL / WARN | refused sudo attempts | Find the user (`--no-redact`). Expected for a script run with `sudo -n` and no rule; otherwise ask the user. |
| C12 FAIL | an admin port (RPC, WebSocket, gRPC) listens beyond loopback | Bind it to loopback in the container port mapping. This needs a planned container restart: plan it, do not rush it. Block the port in the firewall meanwhile. |
| C12 WARN | an unexpected public listener | Identify the program (`ss -tlnp`), close it or add the port to `allowed_public_ports`. |
| C13 FAIL / WARN | the firewall allows more than the peer port and SSH, or is off | Remove the extra rule or enable ufw (allow SSH first, or you lock yourself out). |
| C14 WARN | SSH is open to every address | Best: allow SSH only from your addresses or a VPN, at the cloud firewall and in ufw. If your address changes often, keep key-only login (C02 PASS) and accept the scanning noise. |
| any UNKNOWN | the data was not collected | Read the `collect` lines: `rc` not 0 names the command that failed (usually missing sudo). Fix and re-run. Never read UNKNOWN as "fine". |

After any fix: re-run, and check the validator did not notice (`before.txt` equals `after.txt`).
