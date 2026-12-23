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

# Allowed root for all downloads. Tool-supplied paths must stay under this.
# Same idea as the official filesystem MCP: resolve then is_relative_to.
ALLOWED_ROOT = Path(os.environ.get("YTVAULT_DOWNLOAD_PATH", str(Path.home() / "YTVault"))).resolve()
ALLOWED_ROOT.mkdir(parents=True, exist_ok=True)

mcp = FastMCP("ytvault")
_downloader: Optional[YTDownloader] = None


def _safe_path(raw: str) -> Path:
    """Resolve a user path and ensure it stays under ALLOWED_ROOT.
    Rejects .. traversal and symlinks that escape the root.
    """
    if not raw or not raw.strip():
        return ALLOWED_ROOT
    candidate = Path(raw).expanduser()
    # Relative paths are under the allowed root
    if not candidate.is_absolute():
        candidate = ALLOWED_ROOT / candidate
    resolved = candidate.resolve()
    try:
        resolved.relative_to(ALLOWED_ROOT)
    except ValueError:
        raise ValueError(f"Path outside allowed root: {raw}")
    return resolved


def _check_url(url: str) -> str:
    """Basic URL check — only http/https."""
    u = (url or "").strip()
    if not u.startswith(("http://", "https://")):
        raise ValueError("URL must start with http:// or https://")
    if len(u) > 2048:
        raise ValueError("URL too long")
    return u


def _get_dl(save_path: Optional[str] = None) -> YTDownloader:
    global _downloader
    base = _safe_path(save_path) if save_path else ALLOWED_ROOT
    base.mkdir(parents=True, exist_ok=True)
    if _downloader is None or _downloader.base_download_path != base:
        settings = UserSettings()
        _downloader = YTDownloader(base, settings=settings)
    return _downloader


@mcp.tool()
def get_video_info(url: str) -> str:
    """Get metadata for a YouTube / video URL (title, duration, uploader, id)."""
    try:
        url = _check_url(url)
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
    except Exception as e:
        return json.dumps({"error": str(e)})


@mcp.tool()
def list_formats(url: str) -> str:
    """List available formats for a video (id, resolution, ext, vcodec, acodec)."""
    try:
        url = _check_url(url)
        dl = _get_dl()
        formats = dl.list_formats(url)
        return json.dumps(formats[:40], ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": str(e)})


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
    try:
        url = _check_url(url)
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
    except Exception as e:
        return json.dumps({"error": str(e)})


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
    try:
        url = _check_url(url)
        dl = _get_dl(save_path or None)
        langs = [l.strip() for l in languages.split(",") if l.strip()]
        files = dl.download_subtitles(url, langs=langs or None)
        return json.dumps({
            "status": "ok",
            "files": [str(p) for p in files],
        }, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"error": str(e)})


@mcp.tool()
def set_default_save_path(path: str) -> str:
    """Set the default download directory (must stay under the allowed root)."""
    global ALLOWED_ROOT, _downloader
    try:
        p = _safe_path(path)
        p.mkdir(parents=True, exist_ok=True)
        ALLOWED_ROOT = p
        _downloader = None
        return json.dumps({"default_save_path": str(ALLOWED_ROOT)})
    except Exception as e:
        return json.dumps({"error": str(e)})


@mcp.tool()
def list_downloaded(folder: str = "") -> str:
    """List recently downloaded media files in the save folder (or a sub-folder)."""
    try:
        dl = _get_dl()
        base = _safe_path(folder) if folder else dl.base_download_path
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
    except Exception as e:
        return json.dumps({"error": str(e)})


if __name__ == "__main__":
    mcp.run()
