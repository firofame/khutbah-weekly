#!/bin/bash
# Find the latest Friday khutbah and post it to the "Jumua Khutbah" WhatsApp group.
# Skips sending if that video was already sent (so a retry run is safe).
#
#   ./send_khutbah.sh            # find and send
#   ./send_khutbah.sh --dry-run  # find and print the message, don't send
set -uo pipefail

GROUP="${KHUTBAH_GROUP:-120363414799635160@g.us}"   # Jumua Khutbah
SENDER=/home/ubuntu/whatsapp-sender/send-whatsapp.mjs
DIR="$(cd "$(dirname "$0")" && pwd)"
LAST="$DIR/last_sent.txt"
export PATH="/home/ubuntu/.local/bin:/usr/local/bin:/usr/bin:/bin"

log() { echo "$(date -u '+%F %T UTC') $*"; }

info="$("$DIR/latest_khutbah.py" --verbose 2>&1)" || { log "FIND FAILED: $info"; exit 1; }
url="$(tail -n1 <<<"$info")"
hijri="$(grep -oE '[0-9]{4}/[0-9]{1,2}/[0-9]{1,2}' <<<"$info" | head -n1)"

if [[ -f "$LAST" && "$(cat "$LAST")" == "$url" ]]; then
  log "SKIP: $url already sent (new khutbah not uploaded yet?)"
  exit 0
fi

msg="🕌 Jumu'ah Khutbah – Masjid al-Haram, Makkah
${hijri}هـ

$url"

if [[ "${1:-}" == "--dry-run" ]]; then
  printf '%s\n' "$msg"
  exit 0
fi

out="$(node "$SENDER" "$GROUP" --text "$msg" 2>&1)"; rc=$?
if [[ $rc -eq 0 || $rc -eq 3 ]]; then
  # 3 = sent but no server ack in 30s; it usually still arrives, so don't resend.
  echo "$url" > "$LAST"
  [[ $rc -eq 3 ]] && log "SENT (unacknowledged): $url" || log "SENT: $url"
else
  log "SEND FAILED (exit $rc): $out"
  exit 1
fi
