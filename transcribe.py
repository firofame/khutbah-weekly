#!/home/ubuntu/khutbah-weekly/.venv/bin/python
"""Transcribe a khutbah (Arabic) from YouTube with Gemini.

Usage:
    ./transcribe.py                 # latest khutbah (via latest_khutbah.py)
    ./transcribe.py URL             # a specific video
    ./transcribe.py URL -o out.txt  # also save the transcript to a file

Needs yt-dlp on PATH, google-genai in .venv, and a Gemini API key in
GEMINI_API_KEY or ~/.config/khutbah/gemini_api_key.
"""
import argparse
import logging
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from google import genai
from google.genai import types

DIR = Path(__file__).resolve().parent
MODEL = "gemini-3.5-transcribe"
KEY_FILE = Path.home() / ".config/khutbah/gemini_api_key"

# The transcript also comes back as an audio_transcription part; chunk.text
# already has it, so hide the SDK's "non-text parts" warning.
logging.getLogger("google_genai.types").setLevel(logging.ERROR)


def api_key():
    key = os.environ.get("GEMINI_API_KEY")
    if not key and KEY_FILE.exists():
        key = KEY_FILE.read_text().strip()
    if not key:
        sys.exit(f"No Gemini API key: set GEMINI_API_KEY or write it to {KEY_FILE}")
    return key


def latest_url():
    return subprocess.run(
        [str(DIR / "latest_khutbah.py")], capture_output=True, text=True, check=True
    ).stdout.strip()


def download_audio(url, tmp):
    # 139 = ~49 kbps m4a: small, and plenty for speech. Fall back to any audio.
    subprocess.run(
        ["yt-dlp", "-q", "--no-progress", "-f", "139/ba",
         "-o", f"{tmp}/audio.%(ext)s", url],
        check=True,
    )
    return next(Path(tmp).glob("audio.*"))


MIME = {".m4a": "audio/mp4", ".webm": "audio/webm", ".opus": "audio/ogg", ".mp3": "audio/mpeg"}
INLINE_LIMIT = 20 * 1024 * 1024  # this model can't read Files API uploads, only inline audio


def transcribe(audio, out=None):
    data = audio.read_bytes()
    if len(data) > INLINE_LIMIT * 0.75:  # base64 grows it by a third
        sys.exit(f"Audio is {len(data) >> 20} MB, too big to send inline")
    # audio_transcription_config is only accepted on v1alpha (v1beta rejects it).
    client = genai.Client(api_key=api_key(), http_options={"api_version": "v1alpha"})
    config = types.GenerateContentConfig(
        audio_transcription_config=types.AudioTranscriptionConfig(
            language_codes=["ar"], mode="SMART",
        ),
    )
    audio_part = types.Part.from_bytes(
        data=data, mime_type=MIME.get(audio.suffix, "audio/mp4"))
    parts = []
    for chunk in client.models.generate_content_stream(
        model=MODEL, contents=[audio_part], config=config,
    ):
        if text := chunk.text:
            print(text, end="", flush=True)
            parts.append(text)
    print()
    if out:
        Path(out).write_text("".join(parts).strip() + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("url", nargs="?", help="YouTube URL (default: latest khutbah)")
    ap.add_argument("-o", "--output", help="also write the transcript here")
    args = ap.parse_args()

    url = args.url or latest_url()
    print(f"Transcribing {url}", file=sys.stderr)
    with tempfile.TemporaryDirectory() as tmp:
        transcribe(download_audio(url, tmp), args.output)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        sys.exit(f"{e.cmd[0]} failed (exit {e.returncode})")
