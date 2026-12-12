#!/home/ubuntu/khutbah-weekly/.venv/bin/python
"""Transcribe a khutbah (Arabic) from YouTube with Gemini.

Usage:
    ./transcribe.py                 # latest khutbah (via latest_khutbah.py)
    ./transcribe.py URL             # a specific video
    ./transcribe.py URL -o out.txt  # also save the transcript to a file
    ./transcribe.py URL --youtube   # give Gemini the link instead of downloading

Needs yt-dlp on PATH (not with --youtube and a URL), google-genai in .venv, and
a Gemini API key in GEMINI_API_KEY or ~/.config/khutbah/gemini_api_key.

--youtube sends the public YouTube link straight to Gemini (a preview feature;
the free tier allows 8 hours of YouTube video a day), so nothing is downloaded.
It's for places where YouTube blocks yt-dlp, such as GitHub Actions.
"""
import argparse
import logging
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from google import genai
from google.genai import types

DIR = Path(__file__).resolve().parent
MODEL = "gemini-3.5-transcribe"
# For --youtube: the transcribe model only takes inline audio, so use general
# models that accept a YouTube link. Tried in order; busy or out-of-quota moves on.
YOUTUBE_MODELS = ["gemini-3.8-flash", "gemini-3.5-flash"]
YOUTUBE_PROMPT = (
    "Transcribe the Arabic speech in this video word for word, in Arabic script, "
    "from start to finish without skipping or summarizing anything. Output only "
    "the transcript as plain text in paragraphs: no timestamps, speaker labels, "
    "headings, translation or comments."
)
RETRY_WAITS = [120, 300]  # seconds between rounds when every model refused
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


def youtube_request(client, model, url, audio_only):
    video = {"type": "video", "uri": url}
    if audio_only:
        # Only the sound is needed: ~32 tokens a second instead of ~100-300 with frames.
        video["processing"] = {"type": "static", "content_layers": ["audio"]}
    else:
        video["resolution"] = "low"
    return client.interactions.create(
        model=model,
        input=[{"type": "text", "text": YOUTUBE_PROMPT}, video],
        generation_config={"max_output_tokens": 65536, "thinking_level": "low"},
    )


def transcribe_youtube(url, out=None):
    """Transcribe a public YouTube video by giving Gemini its link."""
    from translate import error_kind, output_text  # same helpers as the translation

    # No hidden SDK retries: each one uses up a request from the daily quota.
    client = genai.Client(api_key=api_key(),
                          http_options={"retry_options": {"attempts": 1}})
    audio_only = True
    for rnd, wait in enumerate([0] + RETRY_WAITS):
        if wait:
            print(f"Every model refused; retrying in {wait}s", file=sys.stderr)
            time.sleep(wait)
        for model in YOUTUBE_MODELS:
            while True:
                try:
                    text = output_text(youtube_request(client, model, url, audio_only)).strip()
                except Exception as e:
                    kind = error_kind(e)
                    if (kind is None and audio_only and "400" in str(e)
                            and "API_KEY" not in str(e)):
                        # Audio-only processing may not be offered for YouTube links;
                        # fall back to low-resolution video.
                        print(f"{model}: audio-only refused ({e}); trying low-res video",
                              file=sys.stderr)
                        audio_only = False
                        continue
                    if kind is None:
                        raise
                    print(f"{model}: {'out of quota' if kind == 'quota' else 'busy'}, trying next",
                          file=sys.stderr)
                    break
                if not text:
                    raise RuntimeError(f"{model} returned an empty transcript")
                print(f"Transcribed with {model} from the YouTube link", file=sys.stderr)
                print(text)
                if out:
                    Path(out).write_text(text + "\n")
                return
    sys.exit("Every model is busy or out of quota; try again later")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("url", nargs="?", help="YouTube URL (default: latest khutbah)")
    ap.add_argument("-o", "--output", help="also write the transcript here")
    ap.add_argument("--youtube", action="store_true",
                    help="give Gemini the YouTube link instead of downloading the audio")
    args = ap.parse_args()

    url = args.url or latest_url()
    print(f"Transcribing {url}", file=sys.stderr)
    if args.youtube:
        transcribe_youtube(url, args.output)
        return
    with tempfile.TemporaryDirectory() as tmp:
        transcribe(download_audio(url, tmp), args.output)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        sys.exit(f"{e.cmd[0]} failed (exit {e.returncode})")
