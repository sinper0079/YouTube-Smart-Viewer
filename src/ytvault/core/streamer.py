"""
Streaming service: obtain direct stream URLs for in-app playback.
"""

import logging
from typing import Optional, Dict, Any
from yt_dlp import YoutubeDL

from .models import VideoInfo

logger = logging.getLogger(__name__)


class YTStreamer:
    """Provides stream URLs for real-time playback without full download."""

    def get_stream_url(self, url: str, quality: str = "best") -> Optional[str]:
        """
        Get a direct playable stream URL.

        For progressive formats (video+audio combined) when available.
        Falls back to best format.
        """
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "format": quality,
            "skip_download": True,
        }
        try:
            with YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=False)
                # Prefer direct URL if available
                if "url" in info and info.get("protocol") in ("https", "http"):
                    return info["url"]
                # Look in formats for progressive or best
                formats = info.get("formats", [])
                # Prefer formats with both video and audio (progressive)
                progressive = [f for f in formats if f.get("vcodec") != "none" and f.get("acodec") != "none" and f.get("url")]
                if progressive:
                    return progressive[0]["url"]
                # Fallback to any format with URL
                for f in formats:
                    if f.get("url"):
                        return f["url"]
        except Exception as e:
            logger.error(f"Stream URL extraction failed: {e}")
        return None
