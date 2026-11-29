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

    def __init__(self, base_download_path: Path, progress_callback: Optional[Callable[[DownloadProgress], None]] = None):
        self.base_download_path = Path(base_download_path)
        self.base_download_path.mkdir(parents=True, exist_ok=True)
        self.progress_callback = progress_callback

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
    ) -> Path:
        """
        Download a video to a categorized folder.

        Args:
            url: YouTube URL
            category: Folder name under base path (e.g. channel name, "Music", custom)
            quality: Format selector, e.g. "best", "bestaudio", "bestvideo+bestaudio/best"
            audio_only: If True, download audio only
            custom_filename: Optional template override
        """
        info = self.get_video_info(url)
        target_dir = self._get_target_dir(info, category)
        target_dir.mkdir(parents=True, exist_ok=True)

        outtmpl = str(target_dir / (custom_filename or "%(title)s [%(id)s].%(ext)s"))

        ydl_opts: Dict[str, Any] = {
            "outtmpl": outtmpl,
            "quiet": False,
            "no_warnings": False,
            "progress_hooks": [self._progress_hook],
            "format": "bestaudio/best" if audio_only else quality,
        }

        if audio_only:
            ydl_opts["postprocessors"] = [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }]

        # Prefer merged formats when possible
        if not audio_only and quality == "best":
            ydl_opts["format"] = "bestvideo+bestaudio/best"

        logger.info(f"Downloading {url} to {target_dir}")
        with YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])

        # Return the most recent file in the dir (approx)
        files = sorted(target_dir.glob("*"), key=lambda p: p.stat().st_mtime, reverse=True)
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
