import logging
import re
import time
from pathlib import Path
from typing import Optional, Dict, Any
from yt_dlp import YoutubeDL

from .models import VideoInfo

logger = logging.getLogger(__name__)

# Short-lived cache so the same video doesn't re-extract on every play
_playback_cache: Dict[str, tuple] = {}
_CACHE_TTL = 180  # seconds


def _normalize_bili_url(url: str) -> str:
    """Turn BV..._pN (yt-dlp anthology id) into a real page URL with ?p=N."""
    if not url:
        return url
    m = re.search(r"(BV[0-9A-Za-z]+)_p(\d+)", url)
    if m:
        return f"https://www.bilibili.com/video/{m.group(1)}?p={m.group(2)}"
    m = re.search(r"(av\d+)_p(\d+)", url, re.I)
    if m:
        return f"https://www.bilibili.com/video/{m.group(1)}?p={m.group(2)}"
    return url


class YTStreamer:
    """Provides stream URLs for real-time playback without full download."""

    def get_stream_url(self, url: str, quality: str = "bv*+ba/b") -> Optional[str]:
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
        Prefers a single fast client first; only retries others on failure.
        Results are cached for a short time.
        """
        cache_key = f"{url}|{max_height}"
        now = time.time()
        cached = _playback_cache.get(cache_key)
        if cached and now - cached[0] < _CACHE_TTL:
            return cached[1]

        url = _normalize_bili_url(url)

        height_fmt = f"bv*[height<=?{max_height}][vcodec^=avc1]+ba[acodec^=mp4a]/bv*[height<=?{max_height}]+ba/b"
        progressive_fmt = (
            f"best[acodec!=none][vcodec^=avc1][height<=?{max_height}]/"
            f"best[acodec!=none][vcodec!=none][height<=?{max_height}]/"
            f"best[height<=?{max_height}]/best"
        )
        is_bili = "bilibili.com" in (url or "").lower() or "b23.tv" in (url or "").lower()
        # Bilibili: prefer a single stream with audio, then video+audio
        if is_bili:
            height_fmt = f"best[acodec!=none][vcodec!=none][height<=?{max_height}]/bv*[height<=?{max_height}]+ba/b"
            progressive_fmt = "best[acodec!=none][vcodec!=none]/bv*+ba/b"
        client_sets = [
            None if is_bili else ["mweb"],
            None if is_bili else ["ios"],
            None if is_bili else ["android"],
            None,
        ]
        last_err = None
        info = None
        for clients in client_sets:
            for try_fmt in (height_fmt, progressive_fmt):
                opts = {
                    "quiet": True,
                    "no_warnings": True,
                    "skip_download": True,
                    "format": try_fmt,
                    "socket_timeout": 12,
                    "retries": 2,
                    "fragment_retries": 2,
                    "format_sort": [f"res:{max_height}", "proto:https", "vcodec:h264", "acodec:aac"],
                    "js_runtimes": {"deno": {}},
                }
                if clients:
                    opts["extractor_args"] = {"youtube": {"player_client": clients}}
                if is_bili:
                    opts["http_headers"] = {
                        "Origin": "https://www.bilibili.com",
                        "Referer": "https://www.bilibili.com/",
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
                    }
                    try:
                        from ytvault.core.bili_cookies import bili_cookiefile
                        user_ck = Path.home() / ".ytvault" / "browser_cookies.txt"
                        ck = user_ck if user_ck.exists() else bili_cookiefile()
                        if ck:
                            opts["cookiefile"] = str(ck)
                    except Exception:
                        pass
                try:
                    with YoutubeDL(opts) as ydl:
                        info = ydl.extract_info(url, download=False)
                    if info and (info.get("url") or info.get("formats") or info.get("requested_formats")):
                        break
                    info = None
                except Exception as e:
                    msg = str(e).replace("ERROR: ", "").strip() or e.__class__.__name__
                    last_err = msg
                    # Bilibili often needs a logged-in browser session for formats
                    if is_bili and any(k in msg.lower() for k in ("format", "412", "precondition")):
                        for browser in ("chrome", "edge", "firefox"):
                            try:
                                retry = dict(opts)
                                retry.pop("cookiefile", None)
                                retry["cookiesfrombrowser"] = (browser,)
                                with YoutubeDL(retry) as ydl:
                                    info = ydl.extract_info(url, download=False)
                                if info and (info.get("url") or info.get("formats") or info.get("requested_formats")):
                                    break
                            except Exception:
                                info = None
                        if info:
                            break
                    if not any(k in msg.lower() for k in ("drm", "unavailable", "format", "private")):
                        raise RuntimeError(msg)
            if info:
                break
        if not info:
            hint = ""
            if last_err and ("format" in last_err.lower() or "drm" in last_err.lower()):
                if is_bili:
                    hint = "（Bilibili 需要登入：請在 Chrome 或 Edge 登入 Bilibili 再試）"
                else:
                    hint = "（提示：安裝 deno 可以解決大部分格式問題，見 https://deno.land）"
            raise RuntimeError((last_err or "無法取得影片資訊") + hint)
        if info.get("_type") == "playlist":
            entries = [e for e in (info.get("entries") or []) if e]
            if not entries:
                raise RuntimeError("播放清單內冇可播放的影片")
            info = entries[0]

        title = info.get("title") or url
        requested = info.get("requested_formats")
        result = None
        if requested:
            video = next((f for f in requested if f.get("vcodec") not in (None, "none")), None)
            audio = next((f for f in requested if f.get("vcodec") in (None, "none") and f.get("acodec") not in (None, "none")), None)
            if video is None:
                video = requested[0]
            if not video.get("url"):
                raise RuntimeError("找不到可播放的串流")
            audio_url = audio.get("url") if audio and audio is not video else None
            headers = dict(video.get("http_headers") or {})
            if is_bili:
                headers.setdefault("Referer", "https://www.bilibili.com/")
                headers.setdefault("Origin", "https://www.bilibili.com")
            result = {
                "video": video["url"],
                "audio": audio_url,
                "title": title,
                "headers": headers,
            }
        elif info.get("url"):
            headers = dict(info.get("http_headers") or {})
            if is_bili:
                headers.setdefault("Referer", "https://www.bilibili.com/")
            # If this format has no audio, attach the best audio format
            audio_url = None
            if info.get("acodec") in (None, "none"):
                audio_candidates = [
                    f for f in info.get("formats") or []
                    if f.get("url") and f.get("vcodec") in (None, "none") and f.get("acodec") not in (None, "none")
                ]
                audio_candidates.sort(key=lambda f: f.get("abr") or f.get("tbr") or 0, reverse=True)
                if audio_candidates:
                    audio_url = audio_candidates[0]["url"]
            result = {"video": info["url"], "audio": audio_url, "title": title, "headers": headers}
        else:
            for f in info.get("formats") or []:
                if f.get("url") and f.get("vcodec") not in (None, "none"):
                    result = {"video": f["url"], "audio": None, "title": title, "headers": dict(f.get("http_headers") or {})}
                    break
        if not result:
            raise RuntimeError("找不到可播放的串流")
        _playback_cache[cache_key] = (time.time(), result)
        return result
