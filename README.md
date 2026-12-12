# khutbah-weekly

Publishes a Malayalam voice note of the Friday khutbah from Masjid al-Haram, Makkah (Saudi Quran TV, [@saudiqurantv](https://www.youtube.com/@saudiqurantv)) as a GitHub release.

Each release is tagged by Hijri date (e.g. `khutbah-1448-06-24`) and has the voice note (`malayalam.mp3`), the Malayalam text and the Arabic transcript.

## How it works

`khutbah.py` does everything:

1. Finds the latest "خطبتي وصلاة الجمعة" upload from the channel's Videos page, or takes a YouTube link.
2. Gives Gemini the YouTube link to transcribe the Arabic (nothing is downloaded).
3. Translates the first and second khutbah to Malayalam, leaving out the duas and the salah.
4. Reads it aloud with Gemini TTS (`gemini-3.8-flash-tts`, falling back to `gemini-3.8-flash-lite-tts` when it fails; voice Arlo) into an mp3, in as few requests as possible: it first sends both khutbahs in one request, and splits a request in two only when it comes back cut short or is refused as too long (first at the line between the khutbahs, then at the paragraph nearest the middle).

Transcribing and translating try `gemini-4-hydrogen`, then `gemini-3.8-flash`, `gemini-3.5-flash` and `gemini-3.1-flash-lite`, moving on when one fails.

## GitHub Actions

`.github/workflows/release.yml` runs on Fridays at 16:00, 17:00, 18:00 and 19:00 IST, and skips once that week's release exists. You can also run it from Actions > Khutbah release > Run workflow, with an optional YouTube link. It needs the repository secret `GEMINI_API_KEY`.

The repo is public, so releases are public too.

## Running it yourself

```
pip install google-genai   # and ffmpeg
GEMINI_API_KEY=... python khutbah.py [YOUTUBE_URL]
```

Files go to `out/`.
