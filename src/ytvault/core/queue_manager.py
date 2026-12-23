"""
Download queue manager with thread safety.
"""

from typing import List, Optional, Callable
from pathlib import Path
import logging
import json
import threading

logger = logging.getLogger(__name__)


class DownloadQueue:
    """Sequential download queue with persistent history and thread safety."""

    def __init__(self, downloader, on_progress: Optional[Callable] = None, history_path: Optional[Path] = None):
        self.downloader = downloader
        self.on_progress = on_progress
        self.queue: List[str] = []
        self.history: List[dict] = []
        self.running = False
        self.current: Optional[str] = None
        self._lock = threading.RLock()
        self.history_path = history_path or Path.home() / ".ytvault" / "history.json"
        self.history_path.parent.mkdir(parents=True, exist_ok=True)
        self._load_history()

    def _load_history(self):
        if self.history_path.exists():
            try:
                with self._lock:
                    self.history = json.loads(self.history_path.read_text(encoding="utf-8"))
            except Exception:
                self.history = []

    def _save_history(self):
        try:
            with self._lock:
                data = list(self.history[-200:])
            self.history_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception as e:
            logger.error(f"Failed to save history: {e}")

    def add(self, url: str) -> None:
        if not url:
            return
        with self._lock:
            if url not in self.queue:
                self.queue.append(url)
                logger.info(f"Added to queue: {url}")

    def remove(self, index: int) -> None:
        with self._lock:
            if 0 <= index < len(self.queue):
                removed = self.queue.pop(index)
                logger.info(f"Removed from queue: {removed}")

    def clear(self) -> None:
        with self._lock:
            self.queue.clear()

    def start(self, category: str = "Uncategorized", quality: str = "best",
              audio_only: bool = False, is_playlist: bool = False,
              format_id: Optional[str] = None) -> None:
        with self._lock:
            if self.running or not self.queue:
                return
            self.running = True
        self._process(category, quality, audio_only, is_playlist, format_id)

    def stop(self) -> None:
        with self._lock:
            self.running = False
        if self.on_progress:
            self.on_progress("佇列已停止", 0)

    def retry_failed(self, category: str = "Uncategorized", quality: str = "best",
                     audio_only: bool = False, is_playlist: bool = False,
                     format_id: Optional[str] = None) -> None:
        with self._lock:
            failed = [h["url"] for h in self.history if h.get("status") == "failed"]
        for url in failed:
            self.add(url)
        if failed:
            self.start(category, quality, audio_only, is_playlist, format_id)

    def _process(self, category: str, quality: str, audio_only: bool = False,
                 is_playlist: bool = False, format_id: Optional[str] = None) -> None:
        def worker():
            while True:
                with self._lock:
                    if not self.queue or not self.running:
                        break
                    url = self.queue.pop(0)
                    self.current = url
                # Fetch metadata early so history and progress can show title/duration
                meta = {}
                try:
                    info = self.downloader.get_video_info(url)
                    if info:
                        meta = {
                            "title": getattr(info, "title", None) or url,
                            "duration": getattr(info, "duration", None),
                            "uploader": getattr(info, "uploader", None),
                        }
                except Exception:
                    meta = {"title": url}
                title_short = (meta.get("title") or url)[:60]
                if self.on_progress:
                    self.on_progress(f"正在下載: {title_short}", 0)
                try:
                    # Prefer site-based category so YouTube never lands in Bilibili
                    eff_category = category
                    u = (url or "").lower()
                    if "youtube.com" in u or "youtu.be" in u:
                        if not eff_category or eff_category.lower() == "bilibili":
                            eff_category = "YouTube"
                    elif "bilibili.com" in u or "b23.tv" in u:
                        eff_category = "Bilibili"
                    self.downloader.download(url, category=eff_category, quality=quality,
                                             audio_only=audio_only, is_playlist=is_playlist,
                                             format_id=format_id)
                    with self._lock:
                        self.history.append({
                            "url": url,
                            "status": "success",
                            "error": None,
                            **meta,
                        })
                    self._save_history()
                    if self.on_progress:
                        self.on_progress(f"完成: {title_short}", 100)
                except Exception as e:
                    logger.error(f"Queue item failed: {e}")
                    with self._lock:
                        self.history.append({
                            "url": url,
                            "status": "failed",
                            "error": str(e),
                            **meta,
                        })
                    self._save_history()
                    if self.on_progress:
                        self.on_progress(f"失敗: {e}", 0)
            with self._lock:
                self.running = False
                self.current = None
            if self.on_progress:
                self.on_progress("佇列完成", 100)

        threading.Thread(target=worker, daemon=True).start()
