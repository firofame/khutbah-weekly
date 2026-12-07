#!/bin/bash
# Find the latest Friday khutbah and post it to the "Jumua Khutbah" WhatsApp group:
# first the YouTube link, then a Malayalam voice note (transcribe -> translate -> TTS).
# Each part is sent once per khutbah, and finished steps are kept in work/, so a
# rerun after a failure resumes where it stopped without spending quota again.
#
#   ./send_khutbah.sh            # find and send
#   ./send_khutbah.sh --dry-run  # find and print the link message, don't send
set -uo pipefail

GROUP="${KHUTBAH_GROUP:-120363414799635160@g.us}"   # Jumua Khutbah
SENDER="${KHUTBAH_SENDER:-/home/ubuntu/whatsapp-sender/send-whatsapp.mjs}"
DIR="$(cd "$(dirname "$0")" && pwd)"
LAST="$DIR/last_sent.txt"          # link already posted
LAST_VOICE="$DIR/last_voice.txt"   # voice note already posted
WORK="$DIR/work"
export PATH="/home/ubuntu/.local/bin:/usr/local/bin:/usr/bin:/bin"

log() { echo "$(date -u '+%F %T UTC') $*"; }

# whatsapp-sender exit 3 = sent but no server ack in 30s; it usually still
# arrives, so treat it as sent rather than resending.
send() {
  local out rc
  out="$(node "$SENDER" "$GROUP" "$@" 2>&1)"; rc=$?
  [[ $rc -eq 3 ]] && log "(unacknowledged by WhatsApp server)"
  [[ $rc -eq 0 || $rc -eq 3 ]] || { log "SEND FAILED (exit $rc): $out"; return 1; }
}

info="$("$DIR/latest_khutbah.py" --verbose 2>&1)" || { log "FIND FAILED: $info"; exit 1; }
url="$(tail -n1 <<<"$info")"
hijri="$(grep -oE '[0-9]{4}/[0-9]{1,2}/[0-9]{1,2}' <<<"$info" | head -n1)"

msg="🕌 Jumu'ah Khutbah – Masjid al-Haram, Makkah
${hijri}هـ

$url"

if [[ "${1:-}" == "--dry-run" ]]; then
  printf '%s\n' "$msg"
  exit 0
fi

# 1. The link.
if [[ -f "$LAST" && "$(cat "$LAST")" == "$url" ]]; then
  link_done=1
else
  send --text "$msg" || exit 1
  echo "$url" > "$LAST"
  log "SENT: $url"
fi

# 2. The Malayalam voice note.
if [[ -f "$LAST_VOICE" && "$(cat "$LAST_VOICE")" == "$url" ]]; then
  [[ -n "${link_done:-}" ]] && log "SKIP: $url already sent (new khutbah not uploaded yet?)"
  exit 0
fi

id="${url##*v=}"
mkdir -p "$WORK"
ar="$WORK/$id.ar.txt" ml="$WORK/$id.ml.txt" ogg="$WORK/$id.ml.ogg"

step() {  # step NAME OUTPUT CMD...: run CMD unless OUTPUT already exists
  local name=$1 file=$2; shift 2
  [[ -s "$file" ]] && return 0
  log "$name..."
  local err
  if ! err="$("$@" 2>&1 >/dev/null)"; then
    rm -f "$file"
    log "$name FAILED: $(tail -n3 <<<"$err")"
    return 1
  fi
  err="$(grep -v '^Transcribing' <<<"$err")"
  [[ -n "$err" ]] && log "$err"
  return 0
}

step "TRANSCRIBE" "$ar"  "$DIR/transcribe.py" "$url" -o "$ar" || exit 1
step "TRANSLATE"  "$ml"  "$DIR/translate.py" "$ar" -o "$ml"   || exit 1
step "TTS"        "$ogg" "$DIR/tts.py" "$ml" -o "$ogg"         || exit 1

send "$ogg" --title "🎧 ഖുത്ബ മലയാളം പരിഭാഷ – ${hijri}" || exit 1
echo "$url" > "$LAST_VOICE"
log "SENT VOICE: $ogg"
