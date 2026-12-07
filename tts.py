#!/home/ubuntu/khutbah-weekly/.venv/bin/python
"""Read Malayalam narration aloud with Gemini TTS.

Usage:
    ./tts.py ml.txt -o khutbah.ogg   # Opus voice note (good for WhatsApp)
    ./tts.py ml.txt -o khutbah.mp3   # or .mp3 / .wav, by extension
    ./translate.py ar.txt | ./tts.py -o khutbah.ogg

Long text is split at paragraph breaks, voiced piece by piece, and joined with
ffmpeg. Needs ffmpeg, google-genai in .venv, and a Gemini API key in
GEMINI_API_KEY or ~/.config/khutbah/gemini_api_key.
"""
import argparse
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from google import genai
from google.genai import types

MODEL = "gemini-3.8-flash-tts"
VOICE = "Arlo"
KEY_FILE = Path.home() / ".config/khutbah/gemini_api_key"
MAX_CHARS = 2000         # per request, ~2 minutes of speech
RETRY_WAITS = [30, 90, 180]  # when the model is busy (503)
CODECS = {".ogg": ["-c:a", "libopus", "-b:a", "32k"],
          ".opus": ["-c:a", "libopus", "-b:a", "32k"],
          ".mp3": ["-c:a", "libmp3lame", "-q:a", "5"],
          ".wav": []}


def api_key():
    key = os.environ.get("GEMINI_API_KEY")
    if not key and KEY_FILE.exists():
        key = KEY_FILE.read_text().strip()
    if not key:
        sys.exit(f"No Gemini API key: set GEMINI_API_KEY or write it to {KEY_FILE}")
    return key


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def chunks(text, limit=MAX_CHARS):
    """Join paragraphs into pieces of at most `limit` chars (a longer paragraph stays whole)."""
    out, cur = [], ""
    for para in (p.strip() for p in text.split("\n\n")):
        if not para:
            continue
        if cur and len(cur) + 2 + len(para) > limit:
            out.append(cur)
            cur = para
        else:
            cur = f"{cur}\n\n{para}" if cur else para
    if cur:
        out.append(cur)
    return out


def speak(client, text, voice):
    config = types.GenerateContentConfig(
        temperature=1,
        response_modalities=["audio"],
        speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice))),
    )
    for attempt, wait in enumerate([0] + RETRY_WAITS):
        if wait:
            log(f"  busy; retrying in {wait}s")
            time.sleep(wait)
        try:
            r = client.models.generate_content(
                model=MODEL, contents="## Transcript:\n" + text, config=config)
            audio = b"".join(p.inline_data.data for p in r.candidates[0].content.parts
                             if p.inline_data and p.inline_data.data)
            if not audio:
                raise RuntimeError(f"No audio returned (finish: {r.candidates[0].finish_reason})")
            return audio
        except Exception as e:
            busy = any(s in str(e) for s in ("503", "UNAVAILABLE", "high demand"))
            if not busy or attempt == len(RETRY_WAITS):
                raise


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("text", nargs="?", help="Malayalam text file (default: stdin)")
    ap.add_argument("-o", "--output", required=True, help=".ogg, .opus, .mp3 or .wav")
    ap.add_argument("--voice", default=VOICE, help=f"prebuilt voice (default {VOICE})")
    args = ap.parse_args()

    out = Path(args.output)
    if out.suffix not in CODECS:
        sys.exit(f"Output must end in one of: {', '.join(CODECS)}")
    text = Path(args.text).read_text() if args.text else sys.stdin.read()
    pieces = chunks(text)
    if not pieces:
        sys.exit("Empty text")

    # No hidden SDK retries: each one uses up a request from the daily quota.
    client = genai.Client(api_key=api_key(), http_options={
        "api_version": "v1beta", "retry_options": {"attempts": 1}})
    with tempfile.TemporaryDirectory() as tmp:
        parts = []
        for i, piece in enumerate(pieces, 1):
            log(f"Voicing part {i}/{len(pieces)} ({len(piece)} chars)")
            # The reply is a complete WAV (24 kHz mono PCM).
            part = Path(tmp) / f"{i:03}.wav"
            part.write_bytes(speak(client, piece, args.voice))
            parts.append(part)
        listing = Path(tmp) / "parts.txt"
        listing.write_text("".join(f"file '{p}'\n" for p in parts))
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
                        "-i", str(listing), *CODECS[out.suffix], str(out)], check=True)
    log(f"Saved {out}")


if __name__ == "__main__":
    main()
