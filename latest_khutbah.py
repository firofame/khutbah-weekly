#!/usr/bin/env python3
"""Print the URL of the latest Friday khutbah from Masjid al-Haram
on the Saudi Quran TV YouTube channel (@saudiqurantv).

Usage:
    ./latest_khutbah.py            # print the URL
    ./latest_khutbah.py --verbose  # also print title and Hijri date to stderr

Needs yt-dlp on PATH.
"""
import re
import subprocess
import sys

CHANNEL_VIDEOS = "https://www.youtube.com/@saudiqurantv/videos"
SCAN_LIMIT = 60  # recent uploads to scan (~10 per week)

# e.g. "خطبتي وصلاة الجمعة من المسجد الحرام بمكة المكرمة  - 1448/6/24هـ"
KHUTBAH_RE = re.compile(r"خطب(?:ة|تي)\s+وصلاة\s+الجمعة")
HIJRI_RE = re.compile(r"(\d{4})/(\d{1,2})/(\d{1,2})")


def list_videos():
    out = subprocess.run(
        [
            "yt-dlp", "--flat-playlist", "--playlist-end", str(SCAN_LIMIT),
            "--print", "%(id)s\t%(title)s", CHANNEL_VIDEOS,
        ],
        capture_output=True, text=True, check=True,
    ).stdout
    for line in out.splitlines():
        vid, _, title = line.partition("\t")
        if vid and title:
            yield vid, title


def main():
    verbose = "--verbose" in sys.argv[1:]
    candidates = []
    for order, (vid, title) in enumerate(list_videos()):
        if not KHUTBAH_RE.search(title):
            continue
        m = HIJRI_RE.search(title)
        hijri = tuple(map(int, m.groups())) if m else (0, 0, 0)
        # Newest Hijri date wins; channel order (newest first) breaks ties.
        candidates.append((hijri, -order, vid, title))

    if not candidates:
        sys.exit(f"No Friday khutbah found in the last {SCAN_LIMIT} uploads.")

    hijri, _, vid, title = max(candidates)
    if verbose:
        print(f"{title}\nHijri: {hijri[0]}/{hijri[1]}/{hijri[2]}", file=sys.stderr)
    print(f"https://www.youtube.com/watch?v={vid}")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        sys.exit(f"yt-dlp failed:\n{e.stderr}")
