# khutbah-weekly

Posts the latest Friday khutbah from Masjid al-Haram, Makkah (Saudi Quran TV, [@saudiqurantv](https://www.youtube.com/@saudiqurantv)) to a WhatsApp group.

- `latest_khutbah.py`: prints the URL of the newest "خطبتي وصلاة الجمعة" upload (`--verbose` adds the title and Hijri date). Needs `yt-dlp`.
- `send_khutbah.sh`: finds it and sends it to the group with [whatsapp-sender](https://github.com/firofame/whatsapp-sender): first the link, then a Malayalam voice note made by `transcribe.py` → `translate.py` → `tts.py`. Each is sent once per khutbah (`last_sent.txt`, `last_voice.txt`), and finished steps are kept in `work/`, so it is safe to run repeatedly and a failed step resumes on the next run. `--dry-run` prints the link message without sending. Set `KHUTBAH_GROUP` to use another group ID, or `KHUTBAH_SENDER` to swap the sender script (for testing).
- `transcribe.py`: downloads a khutbah's audio and prints its Arabic transcript using Gemini (`gemini-3.5-transcribe`). With no URL it uses the latest khutbah; `-o FILE` also saves the transcript. Needs `.venv` (`python3 -m venv .venv && .venv/bin/pip install google-genai`) and a Gemini API key in `GEMINI_API_KEY` or `~/.config/khutbah/gemini_api_key`.
- `translate.py`: translates a transcript (file or stdin) into spoken Malayalam using `translate-prompt.txt`; `-o FILE` also saves it. Tries `gemini-4-hydrogen`, `gemini-3.8-flash`, `gemini-3.5-flash`, then `gemini-3.1-flash-lite`, moving on when a model is busy (503) or out of quota (429), or when it summarizes instead of translating in full (output much shorter than the Arabic). If no model gives a full translation, the longest one is used. It uses Google Search until the first quota error, then continues without it (the free tier usually has no search quota).
- `tts.py`: reads the Malayalam aloud with Gemini TTS (`gemini-3.8-flash-tts`, voice Arlo; `--voice` to change) and writes `-o FILE` as `.ogg`/`.opus` (WhatsApp voice note), `.mp3` or `.wav`. Long text is split at paragraph breaks into ~2,000-character requests and joined with ffmpeg.
- `translate-prompt.txt`: prompt for translating a khutbah transcript into spoken Malayalam for TTS.

YouTube blocks this server's Oracle Cloud IP, so yt-dlp is routed through Cloudflare WARP in proxy mode (`--proxy socks5://127.0.0.1:40000` in `~/.config/yt-dlp/config`). Deno must be on PATH for YouTube's JS challenges.

## Cron (server on UTC)

Every 10 minutes, 16:00–17:00 IST on Fridays:

```
30,40,50 10 * * 5 flock -n /tmp/send_khutbah.lock /home/ubuntu/khutbah-weekly/send_khutbah.sh >> /home/ubuntu/khutbah-weekly/khutbah.log 2>&1
0,10,20,30 11 * * 5 flock -n /tmp/send_khutbah.lock /home/ubuntu/khutbah-weekly/send_khutbah.sh >> /home/ubuntu/khutbah-weekly/khutbah.log 2>&1
```
