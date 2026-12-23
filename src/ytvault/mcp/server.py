"""
YTVault MCP server.

Exposes download / info / subtitle tools over stdio so other LLMs
(nanobot, Claude Desktop, etc.) can control the downloader.

Run:
    python -m ytvault.mcp.server
or
    python src/ytvault/mcp/server.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

try:
    from mcp.server.fastmcp import FastMCP
except ImportError:
    raise SystemExit(
        "mcp package not installed. Run: pip install mcp"
    )

from ytvault.core.downloader import YTDownloader
from ytvault.core.settings import UserSettings

# Default save location; can be overridden by tool calls or env.
DEFAULT_PATH = Path(os.environ.get("YTVAULT_DOWNLOAD_PATH", str(Path.home() / "YTVault")))

mcp = FastMCP("ytvault")
_downloader: Optional[YTDownloader] = None


def _get_dl(save_path: Optional[str] = None) -> YTDownloader:
    global _downloader
    base = Path(save_path) if save_path else DEFAULT_PATH
    base.mkdir(parents=True, exist_ok=True)
    if _downloader is None or _downloader.base_download_path != base:
        settings = UserSettings()
        _downloader = YTDownloader(base, settings=settings)
    return _downloader


@mcp.tool()
def get_video_info(url: str) -> str:
    """Get metadata for a YouTube / video URL (title, duration, uploader, id)."""
    dl = _get_dl()
    info = dl.get_video_info(url)
    return json.dumps({
        "id": info.id,
        "title": info.title,
        "uploader": info.uploader,
        "duration": info.duration,
        "url": info.url or url,
        "thumbnail": info.thumbnail,
    }, ensure_ascii=False)


@mcp.tool()
def list_formats(url: str) -> str:
    """List available formats for a video (id, resolution, ext, vcodec, acodec)."""
    dl = _get_dl()
    formats = dl.list_formats(url)
    return json.dumps(formats[:40], ensure_ascii=False)


@mcp.tool()
def download_video(
    url: str,
    quality: str = "720",
    category: str = "",
    save_path: str = "",
    audio_only: bool = False,
) -> str:
    """Download a video or audio.

    Args:
        url: YouTube / Bilibili / etc. URL
        quality: preset id — 1080, 720, 480, 360, 240, mp3, flac, or a yt-dlp format selector
        category: sub-folder name under save_path (optional)
        save_path: absolute directory to save into (overrides default)
        audio_only: if true, extract audio only
    """
    dl = _get_dl(save_path or None)
    path = dl.download(
        url,
        category=category or None,
        quality=quality,
        audio_only=audio_only,
        format_id=quality if quality in ("1080", "720", "480", "360", "240", "mp3", "flac") else None,
    )
    return json.dumps({
        "status": "ok",
        "file": str(path),
        "save_path": str(dl.base_download_path),
    }, ensure_ascii=False)


@mcp.tool()
def download_subtitles(
    url: str,
    languages: str = "zh-HK,zh-Hant,en",
    save_path: str = "",
) -> str:
    """Download subtitles only (no video).

    Args:
        url: video URL
        languages: comma-separated language codes (e.g. "zh-HK,en")
        save_path: directory to write subtitle files into
    """
    dl = _get_dl(save_path or None)
    langs = [l.strip() for l in languages.split(",") if l.strip()]
    files = dl.download_subtitles(url, langs=langs or None)
    return json.dumps({
        "status": "ok",
        "files": [str(p) for p in files],
    }, ensure_ascii=False)


@mcp.tool()
def set_default_save_path(path: str) -> str:
    """Set the default download directory for subsequent calls."""
    global DEFAULT_PATH, _downloader
    p = Path(path).expanduser().resolve()
    p.mkdir(parents=True, exist_ok=True)
    DEFAULT_PATH = p
    _downloader = None  # force recreate
    return json.dumps({"default_save_path": str(DEFAULT_PATH)})


@mcp.tool()
def list_downloaded(folder: str = "") -> str:
    """List recently downloaded media files in the save folder (or a sub-folder)."""
    dl = _get_dl()
    base = dl.base_download_path / folder if folder else dl.base_download_path
    if not base.exists():
        return json.dumps({"files": []})
    exts = {".mp4", ".mkv", ".webm", ".mp3", ".flac", ".srt", ".vtt"}
    files = sorted(
        (p for p in base.rglob("*") if p.is_file() and p.suffix.lower() in exts),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    return json.dumps({
        "folder": str(base),
        "files": [{"name": p.name, "path": str(p), "size": p.stat().st_size} for p in files[:50]],
    }, ensure_ascii=False)


if __name__ == "__main__":
    mcp.run()
