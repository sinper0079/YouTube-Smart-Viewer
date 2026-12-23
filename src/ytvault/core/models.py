"""
Data models for YTVault.
"""

from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any
from datetime import datetime


@dataclass
class VideoInfo:
    """Represents metadata of a YouTube video."""
    id: str
    title: str
    url: str = ""
    uploader: str = ""
    channel: str = ""
    duration: Optional[int] = None
    upload_date: Optional[str] = None
    description: Optional[str] = None
    thumbnail: Optional[str] = None
    categories: List[str] = field(default_factory=list)
    tags: List[str] = field(default_factory=list)
    view_count: Optional[int] = None
    like_count: Optional[int] = None
    formats: List[Dict[str, Any]] = field(default_factory=list)
    is_live: bool = False
    webpage_url: Optional[str] = None

    @classmethod
    def from_yt_dlp(cls, info: Dict[str, Any]) -> "VideoInfo":
        """Create VideoInfo from yt-dlp extract_info dict."""
        return cls(
            id=info.get("id", ""),
            title=info.get("title", "Unknown"),
            url=info.get("webpage_url") or info.get("url", ""),
            uploader=info.get("uploader", "Unknown"),
            channel=info.get("channel") or info.get("uploader", "Unknown"),
            duration=info.get("duration"),
            upload_date=info.get("upload_date"),
            description=info.get("description"),
            thumbnail=info.get("thumbnail"),
            categories=info.get("categories") or [],
            tags=info.get("tags") or [],
            view_count=info.get("view_count"),
            like_count=info.get("like_count"),
            formats=info.get("formats") or [],
            is_live=info.get("is_live", False),
            webpage_url=info.get("webpage_url"),
        )


@dataclass
class DownloadProgress:
    """Progress information during download."""
    status: str
    downloaded_bytes: int = 0
    total_bytes: Optional[int] = None
    speed: Optional[float] = None
    eta: Optional[int] = None
    filename: Optional[str] = None
    percent: float = 0.0

    @classmethod
    def from_hook(cls, d: Dict[str, Any]) -> "DownloadProgress":
        status = d.get("status", "unknown")
        downloaded = d.get("downloaded_bytes", 0)
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        percent = (downloaded / total * 100) if total else 0.0
        return cls(
            status=status,
            downloaded_bytes=downloaded,
            total_bytes=total,
            speed=d.get("speed"),
            eta=d.get("eta"),
            filename=d.get("filename"),
            percent=percent,
        )
