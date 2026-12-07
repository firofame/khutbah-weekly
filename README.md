# khutbah-weekly

Posts the latest Friday khutbah from Masjid al-Haram, Makkah (Saudi Quran TV, [@saudiqurantv](https://www.youtube.com/@saudiqurantv)) to a WhatsApp group.

- `latest_khutbah.py`: prints the URL of the newest "خطبتي وصلاة الجمعة" upload (`--verbose` adds the title and Hijri date). Needs `yt-dlp`.
- `send_khutbah.sh`: finds it and sends it to the group with [whatsapp-sender](https://github.com/firofame/whatsapp-sender). A link already in `last_sent.txt` is skipped, so it is safe to run repeatedly. `--dry-run` prints the message without sending. Set `KHUTBAH_GROUP` to use another group ID.
- `translate-prompt.txt`: prompt for translating a khutbah transcript into spoken Malayalam for TTS.

## Cron (server on UTC)

Every 10 minutes, 16:00–17:00 IST on Fridays:

```
30,40,50 10 * * 5 flock -n /tmp/send_khutbah.lock /home/ubuntu/khutbah-weekly/send_khutbah.sh >> /home/ubuntu/khutbah-weekly/khutbah.log 2>&1
0,10,20,30 11 * * 5 flock -n /tmp/send_khutbah.lock /home/ubuntu/khutbah-weekly/send_khutbah.sh >> /home/ubuntu/khutbah-weekly/khutbah.log 2>&1
```
