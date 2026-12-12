#!/usr/bin/env python3
"""Make a Malayalam voice note of the Friday khutbah from Masjid al-Haram.

    python khutbah.py [YOUTUBE_URL]          # make everything
    python khutbah.py [YOUTUBE_URL] --info   # only find the khutbah, write info.json

With no URL it takes the latest "خطبتي وصلاة الجمعة" upload on Saudi Quran TV
(@saudiqurantv). It writes to out/: arabic.txt (transcript), malayalam.txt
(translation), malayalam.mp3 (voice note) and info.json (url, title, tag).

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
import xml.etree.ElementTree as ET
from pathlib import Path

from google import genai
from google.genai import types

HANDLE = "saudiqurantv"
# Tried in order; if one fails (busy, out of quota, ...) the next one is used.
MODELS = ["gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.5-flash", "gemini-3.1-flash-lite"]
TTS_MODEL = "gemini-3.8-flash-tts"
VOICE = "Arlo"
OUT = Path("out")

# v1beta: the TTS speech settings are rejected on v1. One attempt per call, to save quota.
client = genai.Client(http_options={"api_version": "v1beta", "retry_options": {"attempts": 1}})


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def fetch(url):
    """Page text; YouTube's feed often answers 5xx for a while, so retry those."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"})
    for wait in (10, 30, 60, 120, 0):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode()
        except urllib.error.HTTPError as e:
            if e.code < 500 or not wait:
                raise
            log(f"  {url}: HTTP {e.code}, retrying in {wait}s")
            time.sleep(wait)


def latest_khutbah():
    """(url, title) of the newest Friday khutbah in the channel's RSS feed."""
    page = fetch(f"https://www.youtube.com/@{HANDLE}")
    channel = (re.search(r'"externalId":"(UC[\w-]{22})"', page)
               or re.search(r'rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"', page)
               ).group(1)
    feed = ET.fromstring(fetch(f"https://www.youtube.com/feeds/videos.xml?channel_id={channel}"))
    ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
    for entry in feed.findall("a:entry", ns):  # newest first
        title = entry.findtext("a:title", "", ns)
        if re.search(r"خطب(?:ة|تي)\s+وصلاة\s+الجمعة", title):
            return f"https://www.youtube.com/watch?v={entry.findtext('yt:videoId', '', ns)}", title
    sys.exit("No Friday khutbah in the channel's latest uploads")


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
            log(f"  {model} failed: {str(e)[:200]}")
    sys.exit("Every model failed")


def speak(text):
    """MP3 of the text, voiced in ~2,000-character pieces and joined with ffmpeg."""
    pieces, cur = [], ""
    for para in filter(None, (p.strip() for p in text.split("\n\n"))):
        if cur and len(cur) + len(para) > 2000:
            pieces.append(cur)
            cur = ""
        cur = f"{cur}\n\n{para}".strip()
    pieces.append(cur)

    config = types.GenerateContentConfig(
        response_modalities=["audio"],
        speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=VOICE))))
    with tempfile.TemporaryDirectory() as tmp:
        listing = Path(tmp) / "parts.txt"
        for i, piece in enumerate(pieces, 1):
            log(f"  part {i}/{len(pieces)}")
            for wait in (0, 60, 180):  # the TTS model is often busy
                time.sleep(wait)
                try:
                    r = client.models.generate_content(
                        model=TTS_MODEL, contents="## Transcript:\n" + piece, config=config)
                    audio = b"".join(p.inline_data.data for p in r.candidates[0].content.parts
                                     if p.inline_data and p.inline_data.data)
                    if audio:
                        break
                    log("  TTS returned no audio")
                except Exception as e:
                    log(f"  TTS failed: {str(e)[:200]}")
            else:
                sys.exit("TTS failed")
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
    malayalam = ask(f"Translate to Malayalam:\n\n{arabic}")
    (OUT / "malayalam.txt").write_text(malayalam + "\n")

    log("Voicing...")
    speak(malayalam)
    log(f"Saved to {OUT}/")


if __name__ == "__main__":
    main()
