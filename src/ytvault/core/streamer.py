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

    def get_playback(self, url: str, max_height: int = 1080) -> Dict[str, Any]:
        """
        Resolve playable streams for the in-app player.

        Returns {"video": url, "audio": url or None, "title": str, "headers": dict}.
        "audio" is set when the video stream has no audio track (YouTube now serves
        separate video and audio streams, so the old progressive "best" format is
        often unavailable). Raises RuntimeError with a readable message on failure.
        """
        # Prefer progressive (combined video+audio) formats for reliable sound and faster start.
        # Separate DASH streams often produce silent playback in flet-video / mpv audio-file.
        # Lower height first so the player can start sooner; fall back to separate only if needed.
        # Prefer progressive (muxed) formats so the player has sound without
        # needing a separate audio stream. Fall back to separate only if needed.
        fmt = (
            f"best[acodec!=none][vcodec!=none][height<=720]/"
            f"best[acodec!=none][vcodec!=none][height<=?{max_height}]/"
            f"best[height<=720]/best"
        )
        # Some videos return a false "DRM protected" or "format not available"
        # depending on the player client. Try several client sets and looser formats.
        # Without a JS runtime (deno/node) many clients fail. Try a wide set.
        client_sets = [
            ["mweb"],                   # mobile web often works without JS
            ["web"],
            ["ios"],
            ["android"],
            None,
        ]
        format_tries = [
            "best",                     # most lenient first
            fmt,
            "bestvideo*+bestaudio/best",
        ]
        last_err = None
        info = None
        for clients in client_sets:
            for try_fmt in format_tries:
                opts = {
                    "quiet": True,
                    "no_warnings": True,
                    "skip_download": True,
                    "format": try_fmt,
                    "socket_timeout": 20,
                    "retries": 3,
                    "fragment_retries": 3,
                    "format_sort": ["res:720", "proto:https", "vcodec:h264", "acodec:aac", "fps"],
                    # Explicitly enable deno if present (yt-dlp only auto-detects sometimes)
                    "js_runtimes": {"deno": {}},
                }
                if clients:
                    opts["extractor_args"] = {"youtube": {"player_client": clients}}
                try:
                    with YoutubeDL(opts) as ydl:
                        info = ydl.extract_info(url, download=False)
                    if info:
                        break
                except Exception as e:
                    msg = str(e).replace("ERROR: ", "").strip() or e.__class__.__name__
                    last_err = msg
                    # Retry on DRM, format-not-available, or unavailable
                    if not any(k in msg.lower() for k in ("drm", "unavailable", "format", "private")):
                        raise RuntimeError(msg)
            if info:
                break
        if not info:
            hint = ""
            if last_err and ("format" in last_err.lower() or "drm" in last_err.lower()):
                hint = "（提示：安裝 deno 可以解決大部分格式問題，見 https://deno.land）"
            raise RuntimeError((last_err or "無法取得影片資訊") + hint)
        if not info:
            raise RuntimeError("無法取得影片資訊")
        if info.get("_type") == "playlist":
            entries = [e for e in (info.get("entries") or []) if e]
            if not entries:
                raise RuntimeError("播放清單內冇可播放的影片")
            info = entries[0]

        title = info.get("title") or url
        requested = info.get("requested_formats")
        if requested:
            video = next((f for f in requested if f.get("vcodec") not in (None, "none")), None)
            audio = next((f for f in requested if f.get("vcodec") in (None, "none") and f.get("acodec") not in (None, "none")), None)
            if video is None:
                video = requested[0]
            if not video.get("url"):
                raise RuntimeError("找不到可播放的串流")
            audio_url = audio.get("url") if audio and audio is not video else None
            return {
                "video": video["url"],
                "audio": audio_url,
                "title": title,
                "headers": dict(video.get("http_headers") or {}),
            }
        if info.get("url"):
            return {"video": info["url"], "audio": None, "title": title, "headers": dict(info.get("http_headers") or {})}
        # Last resort: any format with a URL that has video.
        for f in info.get("formats") or []:
            if f.get("url") and f.get("vcodec") not in (None, "none"):
                return {"video": f["url"], "audio": None, "title": title, "headers": dict(f.get("http_headers") or {})}
        raise RuntimeError("找不到可播放的串流")
