"""
Download queue manager.
"""

from typing import List, Optional, Callable
from pathlib import Path
import logging
import json

logger = logging.getLogger(__name__)


class DownloadQueue:
    """Simple sequential download queue with persistent history."""

    def __init__(self, downloader, on_progress: Optional[Callable] = None, history_path: Optional[Path] = None):
        self.downloader = downloader
        self.on_progress = on_progress
        self.queue: List[str] = []
        self.history: List[dict] = []
        self.running = False
        self.current: Optional[str] = None
        self.history_path = history_path or Path.home() / ".ytvault" / "history.json"
        self.history_path.parent.mkdir(parents=True, exist_ok=True)
        self._load_history()

    def _load_history(self):
        if self.history_path.exists():
            try:
                self.history = json.loads(self.history_path.read_text(encoding="utf-8"))
            except Exception:
                self.history = []

    def _save_history(self):
        try:
            self.history_path.write_text(json.dumps(self.history[-200:], indent=2), encoding="utf-8")
        except Exception as e:
            logger.error(f"Failed to save history: {e}")

    def add(self, url: str) -> None:
        if url and url not in self.queue:
            self.queue.append(url)
            logger.info(f"Added to queue: {url}")

    def remove(self, index: int) -> None:
        if 0 <= index < len(self.queue):
            removed = self.queue.pop(index)
            logger.info(f"Removed from queue: {removed}")

    def clear(self) -> None:
        self.queue.clear()

    def start(self, category: str = "Uncategorized", quality: str = "best") -> None:
        if self.running or not self.queue:
            return
        self.running = True
        self._process(category, quality)

    def stop(self) -> None:
        self.running = False
        if self.on_progress:
            self.on_progress("佇列已停止", 0)

    def retry_failed(self, category: str = "Uncategorized", quality: str = "best") -> None:
        failed = [h["url"] for h in self.history if h.get("status") == "failed"]
        for url in failed:
            self.add(url)
        if failed:
            self.start(category, quality)

    def _process(self, category: str, quality: str) -> None:
        import threading

        def worker():
            while self.queue and self.running:
                url = self.queue.pop(0)
                self.current = url
                if self.on_progress:
                    self.on_progress(f"正在下載: {url[:50]}...", 0)
                try:
                    self.downloader.download(url, category=category, quality=quality)
                    self.history.append({"url": url, "status": "success", "error": None})
                    self._save_history()
                    if self.on_progress:
                        self.on_progress(f"完成: {url[:40]}", 100)
                except Exception as e:
                    logger.error(f"Queue item failed: {e}")
                    self.history.append({"url": url, "status": "failed", "error": str(e)})
                    self._save_history()
                    if self.on_progress:
                        self.on_progress(f"失敗: {e}", 0)
            self.running = False
            self.current = None
            if self.on_progress:
                self.on_progress("佇列完成", 100)

        threading.Thread(target=worker, daemon=True).start()
