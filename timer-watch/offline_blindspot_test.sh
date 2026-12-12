#!/usr/bin/env bash
# OFFLINE SIMULATION with stubbed docker/curl/df/sudo. Nothing contacts a validator or Telegram.
# Question: which failures make the healthcheck job exit non-zero WITHOUT sending an alert?
# Usage: offline_blindspot_test.sh <copy of healthcheck script>
set -u
src="$1"; d="$(mktemp -d)"; trap 'rm -rf "$d"' EXIT; mkdir "$d/bin"
printf 'TELEGRAM_BOT_TOKEN=dummy\nTELEGRAM_CHAT_ID=dummy\n' > "$d/env"
sed -e "s#^ENV_FILE=.*#ENV_FILE=$d/env#" -e "s#^STATE_FILE=.*#STATE_FILE=$d/state#" "$src" > "$d/hc.sh"
cat > "$d/bin/docker" <<'S'
#!/bin/bash
[ "$1" = ps ] && { [ "$MODE" = container_down ] || echo postfiatd; exit 0; }
echo '{"result":{"info":{"server_state":"'$([ "$MODE" = not_proposing ] && echo full || echo proposing)'"}}}'
S
cat > "$d/bin/curl" <<'S'
#!/bin/bash
case "$*" in *api.telegram.org*) echo sent >> "$LOG"; exit 0;; esac
[ "$MODE" = rpc_dead ] && exit 7
echo '{"result":{"info":{"server_state":"full","peers":'$([ "$MODE" = low_peers ] && echo 3 || echo 21)',"validated_ledger":{"age":'$([ "$MODE" = stale_ledger ] && echo 900 || echo 2)'}}}}'
S
cat > "$d/bin/df" <<'S'
#!/bin/bash
echo "Filesystem 1024-blocks Used Available Capacity Mounted"; echo "x 1 1 1 $([ "$MODE" = disk_full ] && echo 95 || echo 16)% /"
S
printf '#!/bin/bash\nexec "$@"\n' > "$d/bin/sudo"; chmod +x "$d"/bin/*
printf '%-16s %-22s %s\n' "fault" "exit of runs 1,2,3" "alerts sent in 3 runs"
for m in healthy container_down not_proposing disk_full rpc_dead stale_ledger low_peers; do
  rm -f "$d/state" "$d/log"; : > "$d/log"; ex=""
  for _ in 1 2 3; do MODE=$m LOG="$d/log" PATH="$d/bin:$PATH" bash "$d/hc.sh" >/dev/null 2>&1; ex="$ex $?"; done
  printf '%-16s %-22s %s\n' "$m" "$ex" "$(wc -l < "$d/log" | tr -d ' ')"
done
