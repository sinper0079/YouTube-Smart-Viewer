"""
YouTube downloader service using yt-dlp.
"""

import logging
import shutil
from pathlib import Path
from typing import Callable, Optional, Dict, Any, List
from ytvault.core.platform import CAPABILITIES, find_ffmpeg

from .models import VideoInfo, DownloadProgress
from .format_catalog import PRESETS, get_format
from .settings import UserSettings

logger = logging.getLogger(__name__)

DEFAULT_TEMPLATE = "%(title)s [%(id)s].%(ext)s"
PLAYLIST_TEMPLATE = "%(playlist_title)s/%(playlist_index)02d - %(title)s [%(id)s].%(ext)s"

# speed_profile -> concurrent fragment downloads (used when settings.concurrent_fragments is unset)
SPEED_PROFILES = {"fast": 8, "balanced": 4, "safe": 1}  # lower defaults to reduce YouTube rate-limit risk


def parse_rate_limit(value: str) -> Optional[float]:
    """Convert a rate limit like '2M', '500K' or '1048576' to bytes/sec."""
    if value is None:
        return None
    text = str(value).strip().upper()
    if not text:
        return None
    mult = 1
    if text[-1] in ("K", "M", "G"):
        mult = {"K": 1024, "M": 1024 ** 2, "G": 1024 ** 3}[text[-1]]
        text = text[:-1]
    try:
        rate = float(text) * mult
    except ValueError:
        logger.warning(f"Invalid rate limit: {value}")
        return None
    return rate if rate > 0 else None


# Clients tried when YouTube returns 412 / format errors
_YT_CLIENTS = [
    ["android", "tv", "web"],
    ["android_vr", "ios", "mweb"],
    ["tv", "web_safari"],
]


def _is_bilibili(url: str) -> bool:
    u = (url or "").lower()
    return "bilibili.com" in u or "b23.tv" in u


def resilient_extract(url: str, base_opts: dict):
    """Extract info, retrying player clients on 412 / format errors."""
    opts = dict(base_opts)
    if _is_bilibili(url):
        headers = dict(opts.get("http_headers") or {})
        headers.setdefault("Origin", "https://www.bilibili.com")
        headers.setdefault("Referer", "https://www.bilibili.com/")
        opts["http_headers"] = headers
        if not opts.get("cookiefile"):
            try:
                from ytvault.core.bili_cookies import bili_cookiefile
                ck = bili_cookiefile()
                if ck:
                    opts["cookiefile"] = str(ck)
            except Exception:
                pass
    last = None
    attempts = [None] + _YT_CLIENTS if not _is_bilibili(url) else [None]
    for clients in attempts:
        try:
            o = dict(opts)
            if clients:
                o["extractor_args"] = {"youtube": {"player_client": clients}}
            with YoutubeDL(o) as ydl:
                return ydl.extract_info(url, download=False)
        except Exception as ex:
            last = ex
            msg = str(ex)
            if "412" in msg and _is_bilibili(url):
                try:
                    from ytvault.core.bili_cookies import bili_cookiefile
                    ck = bili_cookiefile(force=True)
                    if ck:
                        opts["cookiefile"] = str(ck)
                        o = dict(opts)
                        with YoutubeDL(o) as ydl:
                            return ydl.extract_info(url, download=False)
                except Exception as retry_ex:
                    last = retry_ex
                    msg = str(retry_ex)
            if "412" not in msg and "format" not in msg.lower() and "DRM" not in msg:
                raise
            logger.info("extract retry after %s", msg.splitlines()[-1][:120])
    if last:
        raise last
    return None


class YTDownloader:
    """Handles downloading videos with yt-dlp, supporting categorization."""

    def __init__(
        self,
        base_download_path: Path,
        progress_callback: Optional[Callable[[DownloadProgress], None]] = None,
        cookiefile: Optional[Path] = None,
        settings: Optional[UserSettings] = None,
    ):
        self.base_download_path = Path(base_download_path)
        self.base_download_path.mkdir(parents=True, exist_ok=True)
        self.progress_callback = progress_callback
        self.settings = settings
        if cookiefile is None and settings is not None and getattr(settings, "cookiefile", ""):
            cookiefile = Path(settings.cookiefile)
        self.cookiefile = cookiefile

    def get_video_info(self, url: str) -> VideoInfo:
        """Extract metadata without downloading."""
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": False,
            "skip_download": True,
        }
        if self.cookiefile and Path(self.cookiefile).exists():
            ydl_opts["cookiefile"] = str(self.cookiefile)
        info = resilient_extract(url, ydl_opts)
        if info and info.get("_type") == "playlist":
            # Playlist URL: describe the playlist itself instead of failing on missing fields
            entries = [e for e in (info.get("entries") or []) if e]
            first = entries[0] if entries else {}
            vi = VideoInfo.from_yt_dlp({**first, **{k: v for k, v in info.items() if v}})
            vi.title = info.get("title") or vi.title
            return vi
        return VideoInfo.from_yt_dlp(info)

    def list_subtitles(self, url: str) -> Dict[str, Any]:
        """List available manual subtitles and auto-generated captions.

        Returns {"manual": {lang: [...]}, "auto": {lang: [...]}, "title": str}.
        Manual tracks are creator-uploaded; auto are YouTube's ASR (often the only ones).
        """
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "listsubtitles": True,
        }
        if self.cookiefile and Path(self.cookiefile).exists():
            ydl_opts["cookiefile"] = str(self.cookiefile)
        with YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
        return {
            "title": (info or {}).get("title") or "",
            "manual": (info or {}).get("subtitles") or {},
            "auto": (info or {}).get("automatic_captions") or {},
        }

    def download_subtitles(self, url: str, langs: Optional[List[str]] = None, out_dir: Optional[Path] = None) -> List[Path]:
        """Download subtitles only (no video). Prefer manual, fall back to auto.

        langs: list of language patterns, e.g. ["en", "zh-HK", "ja"]. Defaults to common set.
        Returns list of written subtitle file paths.
        """
        langs = langs or ["en.*", "zh.*", "ja", "ko", ".*-orig"]
        target = Path(out_dir) if out_dir else self.base_download_path / "Subtitles"
        target.mkdir(parents=True, exist_ok=True)
        ydl_opts: Dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": langs,
            "subtitlesformat": "srt/vtt/best",
            "outtmpl": str(target / "%(title)s [%(id)s].%(ext)s"),
        }
        if self.cookiefile and Path(self.cookiefile).exists():
            ydl_opts["cookiefile"] = str(self.cookiefile)
        # Do not use the video download archive here — it skips subtitle-only runs
        # for videos that were already downloaded.
        ydl_opts["sleep_requests"] = 1.0
        ydl_opts["retries"] = 3
        with YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
        # Collect newly written subtitle files
        files = [p for p in target.rglob("*") if p.suffix.lower() in (".srt", ".vtt", ".ass")]
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return files[:20]

    def _apply_settings(self, ydl_opts: Dict[str, Any]) -> None:
        """Apply UserSettings (SponsorBlock, rate limit, aria2c, fragments, duplicates)."""
        s = self.settings
        if s is None:
            return
        # concurrent_fragments defaults to 8; when left at the default, let the speed profile decide
        explicit = getattr(s, "concurrent_fragments", None)
        profile = SPEED_PROFILES.get(getattr(s, "speed_profile", "balanced"), 8)
        fragments = int(explicit) if explicit and int(explicit) != 8 else profile
        if fragments and int(fragments) > 1:
            ydl_opts["concurrent_fragment_downloads"] = int(fragments)
        rate = parse_rate_limit(getattr(s, "rate_limit", ""))
        if rate:
            ydl_opts["ratelimit"] = rate
        if getattr(s, "use_aria2c", False):
            if shutil.which("aria2c"):
                ydl_opts["external_downloader"] = "aria2c"
            else:
                logger.warning("use_aria2c enabled but aria2c not found; using native downloader")
        sponsor = (getattr(s, "sponsorblock", "") or "").strip()
        if sponsor:
            cats = [c.strip() for c in sponsor.split(",") if c.strip()]
            if cats:
                ydl_opts.setdefault("postprocessors", []).append({
                    "key": "ModifyChapters",
                    "remove_sponsor_segments": cats,
                })
        # Always record downloaded IDs; skip when the setting is on (default True)
        archive = self.base_download_path / ".download_archive.txt"
        ydl_opts["download_archive"] = str(archive)
        if not getattr(s, "skip_duplicates", True):
            # Setting off: still record, but don't skip (yt-dlp only skips when archive is set)
            # To force re-download the user can delete the archive entry.
            pass

        # Anti-block / reliability defaults (can be overridden by extra_args later if needed)
        # Small sleep between metadata requests and a modest concurrent fragment count
        # reduce the chance of YouTube "sign in to confirm you're not a bot" / rate limits.
        ydl_opts.setdefault("sleep_requests", 0.5)
        ydl_opts.setdefault("retries", 10)
        ydl_opts.setdefault("js_runtimes", {"deno": {}})
        ydl_opts.setdefault("fragment_retries", 10)
        # Re-extract and resume if YouTube throttles the connection hard
        ydl_opts.setdefault("throttledratelimit", 100 * 1024)  # 100 KB/s floor


    def list_formats(self, url: str) -> list:
        """Return available formats for debugging. Each item is a short dict."""
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "js_runtimes": {"deno": {}},
        }
        if self.cookiefile and Path(self.cookiefile).exists():
            ydl_opts["cookiefile"] = str(self.cookiefile)
        with YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False) or {}
        out = []
        for f in info.get("formats") or []:
            out.append({
                "id": f.get("format_id"),
                "ext": f.get("ext"),
                "res": f.get("resolution") or f.get("height"),
                "vcodec": f.get("vcodec"),
                "acodec": f.get("acodec"),
                "note": f.get("format_note"),
            })
        return out

    def download(
        self,
        url: str,
        category: Optional[str] = None,
        quality: str = "bv*+ba/b",
        audio_only: bool = False,
        custom_filename: Optional[str] = None,
        is_playlist: bool = False,
        format_id: Optional[str] = None,
    ) -> Path:
        """
        Download a video (or playlist) to a categorized folder.

        Args:
            url: YouTube URL (video or playlist)
            category: Folder name under base path
            quality: Format selector, or a preset id from format_catalog (e.g. "1080")
            audio_only: If True, download audio only
            custom_filename: Optional template override
            is_playlist: If True, treat as playlist and use playlist-aware naming
            format_id: Optional preset id from format_catalog (e.g. "mp3", "flac", "script")
        """
        preset = None
        preset_ids = {p.id for p in PRESETS}
        if format_id:
            preset = get_format(format_id)
        elif quality in preset_ids:
            preset = get_format(quality)
        if preset is not None:
            quality = preset.format_selector
            if preset.audio_only:
                audio_only = True

        info = self.get_video_info(url) if not is_playlist else None
        target_dir = self._get_target_dir(info, category) if info else (self.base_download_path / (category or "Playlists"))
        target_dir.mkdir(parents=True, exist_ok=True)

        template = custom_filename
        if not template and self.settings is not None:
            template = getattr(self.settings, "output_template", "") or None
        if is_playlist:
            outtmpl = str(target_dir / (PLAYLIST_TEMPLATE if not custom_filename else custom_filename))
        else:
            outtmpl = str(target_dir / (template or DEFAULT_TEMPLATE))

        started = __import__("time").time()
        ydl_opts: Dict[str, Any] = {
            "outtmpl": outtmpl,
            "quiet": False,
            "no_warnings": False,
            "progress_hooks": [self._progress_hook],
            "format": "bestaudio/best" if audio_only else quality,
            "noplaylist": not is_playlist,
        }
        if self.cookiefile and Path(self.cookiefile).exists():
            ydl_opts["cookiefile"] = str(self.cookiefile)

        if audio_only:
            codec = "flac" if (preset is not None and preset.id == "flac") else "mp3"
            pp: Dict[str, Any] = {"key": "FFmpegExtractAudio", "preferredcodec": codec}
            if codec == "mp3":
                pp["preferredquality"] = "192"
            ydl_opts["postprocessors"] = [pp]

        if preset is not None and preset.id == "script":
            # Prefer creator-uploaded subs, fall back to YouTube auto-generated.
            # Avoid "all" (causes 429 on translated tracks). Prefer original + common langs.
            ydl_opts["writesubtitles"] = True
            ydl_opts["writeautomaticsub"] = True
            ydl_opts["subtitleslangs"] = ["en.*", "zh.*", "ja", "ko", ".*-orig"]
            ydl_opts["subtitlesformat"] = "srt/vtt/best"
            ydl_opts["skip_download"] = True  # script-only: don't download the video

        if not audio_only and quality == "bv*+ba/b":
            # Desktop merges video+audio. Mobile without ffmpeg takes a single file.
            ydl_opts["format"] = CAPABILITIES.merge_format
        ffmpeg = find_ffmpeg()
        if ffmpeg:
            ydl_opts["ffmpeg_location"] = ffmpeg

        if preset is not None and preset.id == "compress":
            # Smaller file: cap at 720p and prefer efficient codecs
            ydl_opts["format"] = preset.format_selector

        self._apply_settings(ydl_opts)

        logger.info(f"Downloading {'playlist' if is_playlist else 'video'} {url} to {target_dir}")
        # Retry with looser format if the requested one is unavailable
        try:
            with YoutubeDL(ydl_opts) as ydl:
                ydl.download([url])
        except Exception as e:
            msg = str(e)
            # "format not available" and some "DRM" reports are a missing format or
            # a failed JS challenge. Retry a single file, then other player clients.
            if "format" in msg.lower() and "not available" in msg.lower() or "DRM" in msg:
                logger.warning("Format failed, retrying with best: %s", msg.splitlines()[-1][:160])
                ydl_opts["format"] = "best[ext=mp4]/best"
                try:
                    with YoutubeDL(ydl_opts) as ydl:
                        ydl.download([url])
                except Exception as e2:
                    last = e2
                    for clients in _YT_CLIENTS:
                        try:
                            o = dict(ydl_opts)
                            o["extractor_args"] = {"youtube": {"player_client": clients}}
                            with YoutubeDL(o) as ydl:
                                ydl.download([url])
                            last = None
                            break
                        except Exception as e3:
                            last = e3
                    if last:
                        raise last
            else:
                raise

        files = [
            p for p in target_dir.rglob("*")
            if p.is_file() and not p.name.startswith(".") and p.suffix not in (".part", ".ytdl")
        ]
        fresh = [p for p in files if p.stat().st_mtime >= started - 1]
        pool = fresh or files
        pool.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return pool[0] if pool else target_dir

    def _get_target_dir(self, info: VideoInfo, category: Optional[str]) -> Path:
        """Determine target directory based on category or channel."""
        if category:
            # Sanitize category name
            safe_cat = "".join(c for c in category if c.isalnum() or c in " -_").strip()
            return self.base_download_path / safe_cat
        # Default: by channel
        safe_channel = "".join(c for c in info.channel if c.isalnum() or c in " -_").strip() or "Unknown"
        return self.base_download_path / safe_channel

    def _progress_hook(self, d: Dict[str, Any]) -> None:
        progress = DownloadProgress.from_hook(d)
        if self.progress_callback:
            self.progress_callback(progress)
        if progress.status == "finished":
            logger.info(f"Finished: {progress.filename}")
