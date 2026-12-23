"""Subtitle selection and media helpers with no UI dependencies."""

import re
from pathlib import Path
from typing import Iterator, Optional, Tuple

# Languages tried for playback subtitles, in order: Chinese first, then English.
PLAYBACK_SUB_LANGS = ("zh-HK", "zh-Hant", "zh-TW", "zh", "yue", "en", "en-orig")
# flet-video (mpv) can render VTT and SRT; YouTube lists json3 first, which it cannot.
PLAYBACK_SUB_EXTS = ("vtt", "srt")

_YT_ID_RE = re.compile(r"\[([A-Za-z0-9_-]{11})\]")

# Library layout modes: (layout, size)
LIBRARY_MODES = [
    ("list", "small"),
    ("list", "medium"),
    ("list", "large"),
    ("grid", "small"),
    ("grid", "medium"),
    ("grid", "large"),
]
LIBRARY_THUMB = {"small": (180, 100), "medium": (320, 180), "large": (520, 292)}
LIBRARY_GRID_RUNS = {"small": 4, "medium": 3, "large": 2}


def playback_subtitle_candidates(subs) -> Iterator[Tuple[str, str, str]]:
    """Yield (lang, ext, url) for playable subtitle tracks, best first.

    For each language: manual tracks before auto-generated ones, VTT before SRT.
    """
    manual = subs.get("manual") or {}
    auto = subs.get("auto") or {}
    seen = set()
    for lang in PLAYBACK_SUB_LANGS:
        for tracks in (manual, auto):
            formats = tracks.get(lang) or []
            for ext in PLAYBACK_SUB_EXTS:
                for f in formats:
                    sub_url = f.get("url")
                    if (f.get("ext") or "").lower() == ext and sub_url and (lang, ext, sub_url) not in seen:
                        seen.add((lang, ext, sub_url))
                        yield lang, ext, sub_url


def thumbnail_url_from_filename(path: Path) -> Optional[str]:
    """Return a YouTube thumbnail URL if the filename contains a video ID."""
    m = _YT_ID_RE.search(path.stem)
    if m:
        return f"https://i.ytimg.com/vi/{m.group(1)}/mqdefault.jpg"
    return None
