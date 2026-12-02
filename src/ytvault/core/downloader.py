"""
YouTube downloader service using yt-dlp.
"""

import logging
from pathlib import Path
from typing import Callable, Optional, Dict, Any, List
from yt_dlp import YoutubeDL

from .models import VideoInfo, DownloadProgress

logger = logging.getLogger(__name__)


class YTDownloader:
    """Handles downloading videos with yt-dlp, supporting categorization."""

    def __init__(
        self,
        base_download_path: Path,
        progress_callback: Optional[Callable[[DownloadProgress], None]] = None,
        cookiefile: Optional[Path] = None,
    ):
        self.base_download_path = Path(base_download_path)
        self.base_download_path.mkdir(parents=True, exist_ok=True)
        self.progress_callback = progress_callback
        self.cookiefile = cookiefile

    def get_video_info(self, url: str) -> VideoInfo:
        """Extract metadata without downloading."""
        ydl_opts = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": False,
            "skip_download": True,
        }
        with YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            return VideoInfo.from_yt_dlp(info)

    def download(
        self,
        url: str,
        category: Optional[str] = None,
        quality: str = "best",
        audio_only: bool = False,
        custom_filename: Optional[str] = None,
        is_playlist: bool = False,
    ) -> Path:
        """
        Download a video (or playlist) to a categorized folder.

        Args:
            url: YouTube URL (video or playlist)
            category: Folder name under base path
            quality: Format selector
            audio_only: If True, download audio only
            custom_filename: Optional template override
            is_playlist: If True, treat as playlist and use playlist-aware naming
        """
        info = self.get_video_info(url) if not is_playlist else None
        target_dir = self._get_target_dir(info, category) if info else (self.base_download_path / (category or "Playlists"))
        target_dir.mkdir(parents=True, exist_ok=True)

        if is_playlist:
            outtmpl = str(target_dir / "%(playlist_title)s/%(playlist_index)02d - %(title)s [%(id)s].%(ext)s")
        else:
            outtmpl = str(target_dir / (custom_filename or "%(title)s [%(id)s].%(ext)s"))

        ydl_opts: Dict[str, Any] = {
            "outtmpl": outtmpl,
            "quiet": False,
            "no_warnings": False,
            "progress_hooks": [self._progress_hook],
            "format": "bestaudio/best" if audio_only else quality,
            "noplaylist": not is_playlist,
        }
        if self.cookiefile and self.cookiefile.exists():
            ydl_opts["cookiefile"] = str(self.cookiefile)

        if audio_only:
            ydl_opts["postprocessors"] = [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }]

        if not audio_only and quality == "best":
            ydl_opts["format"] = "bestvideo+bestaudio/best"

        logger.info(f"Downloading {'playlist' if is_playlist else 'video'} {url} to {target_dir}")
        with YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])

        files = sorted(target_dir.rglob("*"), key=lambda p: p.stat().st_mtime, reverse=True)
        return files[0] if files else target_dir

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
