"""
Download queue manager.
"""

from typing import List, Optional, Callable
from pathlib import Path
import logging

logger = logging.getLogger(__name__)


class DownloadQueue:
    """Simple sequential download queue."""

    def __init__(self, downloader, on_progress: Optional[Callable] = None):
        self.downloader = downloader
        self.on_progress = on_progress
        self.queue: List[str] = []
        self.running = False
        self.current: Optional[str] = None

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
                    if self.on_progress:
                        self.on_progress(f"完成: {url[:40]}", 100)
                except Exception as e:
                    logger.error(f"Queue item failed: {e}")
                    if self.on_progress:
                        self.on_progress(f"失敗: {e}", 0)
            self.running = False
            self.current = None
            if self.on_progress:
                self.on_progress("佇列完成", 100)

        threading.Thread(target=worker, daemon=True).start()
