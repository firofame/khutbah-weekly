#!/usr/bin/env python3
"""Make a Malayalam voice note of the Friday khutbah from Masjid al-Haram.

    python khutbah.py [YOUTUBE_URL]          # make everything
    python khutbah.py [YOUTUBE_URL] --info   # only find the khutbah, write info.json

With no URL it takes the latest "خطبتي وصلاة الجمعة" upload on Saudi Quran TV
(@saudiqurantv). It writes to out/: arabic.txt (transcript), malayalam.txt
(the two khutbahs in Malayalam, without the duas and salah), malayalam.mp3 (voice note) and info.json (url, title, tag).

Needs google-genai, ffmpeg and GEMINI_API_KEY.
"""
import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from google import genai
from google.genai import types

HANDLE = "saudiqurantv"
# Tried in order; if one fails (busy, out of quota, ...) the next one is used.
MODELS = ["gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.5-flash", "gemini-3.1-flash-lite"]
# Voice models, tried in order; the Lite model is the fallback when the first fails (e.g. out of quota).
TTS_MODELS = ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"]
VOICE = "Arlo"
OUT = Path("out")

# v1beta: the TTS speech settings are rejected on v1. One attempt per call, to save quota.
client = genai.Client(http_options={"api_version": "v1beta", "retry_options": {"attempts": 1}})


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def fetch(url):
    """Page text; retry when YouTube answers 5xx."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"})
    for wait in (10, 30, 0):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode()
        except urllib.error.HTTPError as e:
            if e.code < 500 or not wait:
                raise
            log(f"  {url}: HTTP {e.code}, retrying in {wait}s")
            time.sleep(wait)


def latest_khutbah():
    """(url, title) of the newest Friday khutbah on the channel's Videos tab.

    YouTube's RSS feed answers 503 to GitHub's servers, but the channel page loads,
    so this reads the video list embedded in it (newest first).
    """
    page = fetch(f"https://www.youtube.com/@{HANDLE}/videos")
    start = page.index("ytInitialData = ") + len("ytInitialData = ")
    data, _ = json.JSONDecoder().raw_decode(page, start)
    for vid, title in videos(data):
        if re.search(r"خطب(?:ة|تي)\s+وصلاة\s+الجمعة", title):
            return f"https://www.youtube.com/watch?v={vid}", title
    sys.exit("No Friday khutbah in the channel's latest uploads")


def videos(node):
    """(id, title) of every video in YouTube's page data, in page order."""
    if isinstance(node, dict):
        title = node.get("title")
        if "videoId" in node and isinstance(title, dict):  # videoRenderer
            yield node["videoId"], title.get("simpleText") or "".join(
                r.get("text", "") for r in title.get("runs", []))
        elif "contentId" in node and "metadata" in node:  # lockupViewModel
            meta = node["metadata"].get("lockupMetadataViewModel", {})
            yield node["contentId"], meta.get("title", {}).get("content", "")
        for v in node.values():
            yield from videos(v)
    elif isinstance(node, list):
        for v in node:
            yield from videos(v)


def title_of(url):
    try:
        return json.loads(fetch(f"https://www.youtube.com/oembed?format=json&url={url}"))["title"]
    except Exception:
        return ""


def ask(contents):
    """Text answer from the first model in MODELS that gives one."""
    for model in MODELS:
        try:
            text = client.interactions.create(model=model, input=contents).output_text
            if text and text.strip():
                log(f"  done with {model}")
                return text.strip()
            log(f"  {model}: empty answer")
        except Exception as e:
            log(f"  {model} failed: {str(e)[:600]}")
    sys.exit("Every model failed")


def speak(text):
    """MP3 of the text, in as few TTS requests as possible, joined with ffmpeg.

    It first asks for the whole text in one go. A request that comes back cut short
    (the model's output limit) or is refused as too long is split in two, at the
    line between the khutbahs if there is one, else at the paragraph nearest the middle.
    """
    config = types.GenerateContentConfig(
        response_modalities=["audio"],
        speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=VOICE))))

    def tts(piece):
        """Complete WAV of the piece, or None if it is too long for one request."""
        for wait in (0, 60, 180):  # the TTS models are often busy
            time.sleep(wait)
            for model in TTS_MODELS:
                try:
                    r = client.models.generate_content(
                        model=model, contents="## Transcript:\n" + piece, config=config)
                except genai.errors.ClientError as e:
                    if e.code == 400 and "token" in str(e).lower():  # too long for one request
                        log(f"  {model} refused {len(piece)} characters: {str(e)[:300]}")
                        return None
                    log(f"  {model} failed: {str(e)[:600]}")
                    continue
                except Exception as e:
                    log(f"  {model} failed: {str(e)[:600]}")
                    continue
                c = r.candidates[0] if r.candidates else None
                if not c or not c.content or not c.content.parts:  # e.g. blocked
                    log(f"  {model} returned no audio")
                    continue
                if c.finish_reason == types.FinishReason.MAX_TOKENS:
                    log(f"  {len(piece)} characters is too long for one request")
                    return None
                audio = b"".join(p.inline_data.data for p in c.content.parts
                                 if p.inline_data and p.inline_data.data)
                if audio:
                    log(f"  voiced {len(piece)} characters with {model}")
                    return audio
                log(f"  {model} returned no audio")
        sys.exit("TTS failed")

    too_long = float("inf")  # shortest piece so far that didn't fit; don't try that size again

    def say(piece):
        """WAVs for the piece, splitting it until each part fits one request."""
        nonlocal too_long
        if len(piece) < too_long:
            audio = tts(piece.replace("\n---\n", "\n\n"))
            if audio:
                return [audio]
            too_long = len(piece)
        if "\n---\n" in piece:
            parts = piece.split("\n---\n", 1)
        else:
            paras = [p for p in piece.split("\n\n") if p.strip()]
            if len(paras) < 2:
                paras = re.split(r"(?<=[.?!])\s+", piece)
            if len(paras) < 2:
                sys.exit("TTS failed: one sentence is too long")
            sizes = [sum(len(p) for p in paras[:i]) for i in range(1, len(paras))]
            cut = min(range(len(sizes)), key=lambda i: abs(sizes[i] - len(piece) / 2)) + 1
            parts = ["\n\n".join(paras[:cut]), "\n\n".join(paras[cut:])]
        return say(parts[0].strip()) + say(parts[1].strip())

    wavs = say(text)
    with tempfile.TemporaryDirectory() as tmp:
        listing = Path(tmp) / "parts.txt"
        for i, audio in enumerate(wavs, 1):
            part = Path(tmp) / f"{i:03}.wav"  # each reply is a complete WAV
            part.write_bytes(audio)
            with listing.open("a") as f:
                f.write(f"file '{part}'\n")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
                        "-i", str(listing), "-c:a", "libmp3lame", "-q:a", "5",
                        str(OUT / "malayalam.mp3")], check=True)


def main():
    urls = [a for a in sys.argv[1:] if not a.startswith("--")]
    if urls:
        url = urls[0]
        title = title_of(url)
    else:
        url, title = latest_khutbah()
    vid = re.search(r"(?:v=|youtu\.be/|/live/|/shorts/)([\w-]{11})", url).group(1)
    m = re.search(r"(\d{4})/(\d{1,2})/(\d{1,2})", title)
    tag = "khutbah-" + ("{}-{:0>2}-{:0>2}".format(*m.groups()) if m else vid)
    OUT.mkdir(exist_ok=True)
    (OUT / "info.json").write_text(json.dumps(
        {"url": url, "title": title, "tag": tag, "hijri": "/".join(m.groups()) if m else ""},
        ensure_ascii=False))
    log(f"{tag}: {title}\n{url}")
    if "--info" in sys.argv:
        return

    log("Transcribing...")
    arabic = ask([{"type": "text", "text": "Transcribe the Arabic speech in this video, word for word."},
                  {"type": "video", "uri": url, "resolution": "low"}])
    (OUT / "arabic.txt").write_text(arabic + "\n")

    log("Translating...")
    malayalam = ask("Translate the first khutbah and the second khutbah to Malayalam. "
                    "Leave out the duas and the salah. Put a line with only --- between "
                    f"the two khutbahs.\n\n{arabic}")
    (OUT / "malayalam.txt").write_text(malayalam + "\n")

    log("Voicing...")
    speak(malayalam)
    log(f"Saved to {OUT}/")


if __name__ == "__main__":
    main()
