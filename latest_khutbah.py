#!/usr/bin/env python3
"""Print the URL of the latest Friday khutbah from Masjid al-Haram
on the Saudi Quran TV YouTube channel (@saudiqurantv).

Usage:
    ./latest_khutbah.py            # print the URL
    ./latest_khutbah.py --verbose  # also print title and Hijri date to stderr
    ./latest_khutbah.py --rss      # use the channel's RSS feed instead of yt-dlp
    ./latest_khutbah.py --json     # print url, id, title and Hijri date as JSON
    ./latest_khutbah.py URL --json # describe a given video instead of searching

By default this needs yt-dlp on PATH. --rss and URL need only Python, so they
also work where yt-dlp is blocked (e.g. GitHub Actions). The RSS feed lists
the newest 15 uploads; set KHUTBAH_CHANNEL_ID to skip looking up the channel ID.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

HANDLE = "saudiqurantv"
CHANNEL_VIDEOS = f"https://www.youtube.com/@{HANDLE}/videos"
SCAN_LIMIT = 60  # recent uploads to scan with yt-dlp (~10 per week)

# e.g. "خطبتي وصلاة الجمعة من المسجد الحرام بمكة المكرمة  - 1448/6/24هـ"
KHUTBAH_RE = re.compile(r"خطب(?:ة|تي)\s+وصلاة\s+الجمعة")
HIJRI_RE = re.compile(r"(\d{4})/(\d{1,2})/(\d{1,2})")
ID_RE = re.compile(r"(?:v=|youtu\.be/|/live/|/shorts/)([\w-]{11})")
UA = {"User-Agent": "Mozilla/5.0 (compatible; khutbah-weekly)",
      "Accept-Language": "en"}
ATOM = "{http://www.w3.org/2005/Atom}"
YT = "{http://www.youtube.com/xml/schemas/2015}"


def fetch(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def list_videos_ytdlp():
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


def channel_id():
    if cid := os.environ.get("KHUTBAH_CHANNEL_ID"):
        return cid
    page = fetch(f"https://www.youtube.com/@{HANDLE}")
    m = (re.search(r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"', page)
         or re.search(r'"externalId":"(UC[\w-]{22})"', page))
    if not m:
        raise RuntimeError(f"Couldn't find the channel ID of @{HANDLE}; set KHUTBAH_CHANNEL_ID")
    return m.group(1)


def list_videos_rss():
    feed = fetch(f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id()}")
    for entry in ET.fromstring(feed).iter(f"{ATOM}entry"):
        vid = entry.findtext(f"{YT}videoId")
        title = entry.findtext(f"{ATOM}title")
        if vid and title:
            yield vid, title


def hijri_of(title):
    m = HIJRI_RE.search(title)
    return tuple(map(int, m.groups())) if m else (0, 0, 0)


def latest(videos, scanned):
    candidates = []
    for order, (vid, title) in enumerate(videos):
        if KHUTBAH_RE.search(title):
            # Newest Hijri date wins; channel order (newest first) breaks ties.
            candidates.append((hijri_of(title), -order, vid, title))
    if not candidates:
        sys.exit(f"No Friday khutbah found in the last {scanned} uploads.")
    _, _, vid, title = max(candidates)
    return vid, title


def describe(url):
    """Video id and title of a given URL, via YouTube's oEmbed (no yt-dlp)."""
    m = ID_RE.search(url)
    if not m:
        sys.exit(f"Not a YouTube video URL: {url}")
    vid = m.group(1)
    q = urllib.parse.urlencode({"url": f"https://www.youtube.com/watch?v={vid}", "format": "json"})
    try:
        title = json.loads(fetch(f"https://www.youtube.com/oembed?{q}"))["title"]
    except Exception as e:  # the title is only for naming; carry on without it
        print(f"Couldn't get the title of {vid}: {e}", file=sys.stderr)
        title = ""
    return vid, title


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("url", nargs="?", help="describe this video instead of finding the latest")
    ap.add_argument("--verbose", action="store_true", help="print title and Hijri date to stderr")
    ap.add_argument("--rss", action="store_true", help="use the RSS feed instead of yt-dlp")
    ap.add_argument("--json", action="store_true", help="print url, id, title, hijri as JSON")
    args = ap.parse_args()

    if args.url:
        vid, title = describe(args.url)
    elif args.rss:
        vid, title = latest(list_videos_rss(), "15")
    else:
        vid, title = latest(list_videos_ytdlp(), SCAN_LIMIT)
    hijri = hijri_of(title)
    hijri_str = "/".join(map(str, hijri)) if hijri[0] else ""
    url = f"https://www.youtube.com/watch?v={vid}"
    if args.verbose:
        print(f"{title}\nHijri: {hijri_str or '?'}", file=sys.stderr)
    if args.json:
        print(json.dumps({"url": url, "id": vid, "title": title, "hijri": hijri_str},
                         ensure_ascii=False))
    else:
        print(url)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as e:
        sys.exit(f"yt-dlp failed:\n{e.stderr}")
    except (OSError, ET.ParseError, RuntimeError) as e:
        sys.exit(f"Lookup failed: {e}")
