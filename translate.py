#!/home/ubuntu/khutbah-weekly/.venv/bin/python
"""Translate an Arabic khutbah transcript into spoken Malayalam with Gemini.

Usage:
    ./translate.py transcript.txt            # print the Malayalam
    ./translate.py transcript.txt -o ml.txt  # also save it
    ./transcribe.py | ./translate.py         # read from stdin

The instructions come from translate-prompt.txt. Needs google-genai in .venv
and a Gemini API key in GEMINI_API_KEY or ~/.config/khutbah/gemini_api_key.
"""
import argparse
import os
import sys
import time
from pathlib import Path

from google import genai

DIR = Path(__file__).resolve().parent
# Tried in this order; a model that is busy or out of quota falls through to the next.
MODELS = [
    "models/gemini-4-hydrogen",
    "models/gemini-3.8-flash",
    "models/gemini-3.5-flash",
    "models/gemini-3.1-flash-lite",
]
KEY_FILE = Path.home() / ".config/khutbah/gemini_api_key"
RETRY_WAITS = [120, 300]  # seconds between rounds when every model refused
# The weaker models tend to summarize. A full translation came out at 1.1x the length
# of the Arabic, summaries at 0.4-0.6x, so anything under this counts as condensed.
MIN_LENGTH_RATIO = 0.8
# Free tier: ~20 requests/day per model, so keep total attempts per run low.


def api_key():
    key = os.environ.get("GEMINI_API_KEY")
    if not key and KEY_FILE.exists():
        key = KEY_FILE.read_text().strip()
    if not key:
        sys.exit(f"No Gemini API key: set GEMINI_API_KEY or write it to {KEY_FILE}")
    return key


def error_kind(err):
    """'quota' (429), 'busy' (503), or None for anything else."""
    text = str(err)
    if any(s in text for s in ("429", "too_many_requests", "RESOURCE_EXHAUSTED", "quota")):
        return "quota"
    if any(s in text for s in ("503", "UNAVAILABLE", "service_unavailable", "high demand")):
        return "busy"
    return None


def output_text(interaction):
    """The final answer: text parts of the last step that has any."""
    for step in reversed(interaction.steps or []):
        texts = [c.text for c in (getattr(step, "content", None) or [])
                 if getattr(c, "type", None) == "text" and getattr(c, "text", None)]
        if texts:
            return "".join(texts)
    raise RuntimeError(f"No text in the response: {interaction.steps[-1:]!r}")


def translate(transcript):
    # No hidden SDK retries: each one uses up a request from the daily quota.
    client = genai.Client(api_key=api_key(),
                          http_options={"retry_options": {"attempts": 1}})
    prompt = (DIR / "translate-prompt.txt").read_text()
    # Search helps it find the exact meaning of quoted verses and hadith, but the
    # free tier often has no search quota; then carry on without it.
    search = True
    short = {}  # condensed translations by model, used only if nothing better turns up
    for rnd, wait in enumerate([0] + RETRY_WAITS):
        if wait:
            log(f"No full translation yet; retrying in {wait}s ({rnd}/{len(RETRY_WAITS)})")
            time.sleep(wait)
        for model in MODELS:
            if model in short:
                continue
            name = model.removeprefix("models/")
            while True:
                try:
                    interaction = client.interactions.create(
                        model=model,
                        input=transcript,
                        system_instruction=prompt,
                        tools=[{"type": "google_search"}] if search else None,
                        generation_config={"max_output_tokens": 65536,
                                           "thinking_level": "high"},
                    )
                    text = output_text(interaction)
                    if len(text) < MIN_LENGTH_RATIO * len(transcript):
                        log(f"{name}: condensed ({len(text)} chars from {len(transcript)}), trying next")
                        short[model] = text
                        break
                    log(f"Translated with {name}{'' if search else ' (no search)'}")
                    return text
                except Exception as e:
                    kind = error_kind(e)
                    if kind is None:
                        raise
                    if kind == "quota" and search:
                        log(f"{name}: no quota with Google Search; continuing without it")
                        search = False
                        continue
                    log(f"{name}: {'out of quota' if kind == 'quota' else 'busy'}, trying next")
                    break
        if len(short) == len(MODELS):
            break
    if short:
        log("Only condensed translations available; using the longest")
        return max(short.values(), key=len)
    sys.exit("Every model is busy or out of quota; try again later")


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("transcript", nargs="?", help="Arabic transcript file (default: stdin)")
    ap.add_argument("-o", "--output", help="also write the translation here")
    args = ap.parse_args()

    src = Path(args.transcript).read_text() if args.transcript else sys.stdin.read()
    if not src.strip():
        sys.exit("Empty transcript")
    text = translate(src).strip() + "\n"
    sys.stdout.write(text)
    if args.output:
        Path(args.output).write_text(text)


if __name__ == "__main__":
    main()
