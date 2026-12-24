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
    """Download queue with persistent history, persistent pending items, and two workers."""

    def __init__(self, downloader, on_progress: Optional[Callable] = None, history_path: Optional[Path] = None):
        self.downloader = downloader
        self.on_progress = on_progress
        self.queue: List[dict] = []
        self.history: List[dict] = []
        self.running = False
        self.current: Optional[str] = None
        self.active: List[str] = []
        self.workers = 2
        self._lock = threading.RLock()
        self.history_path = history_path or Path.home() / ".ytvault" / "history.json"
        self.queue_path = self.history_path.parent / "queue.json"
        self.history_path.parent.mkdir(parents=True, exist_ok=True)
        self._load_history()
        self._load_queue()

    def _load_history(self):
        if self.history_path.exists():
            try:
                with self._lock:
                    self.history = json.loads(self.history_path.read_text(encoding="utf-8"))
            except Exception:
                self.history = []

    def _save_history(self):
        """Persist history to disk."""
        try:
            with self._lock:
                self.history_path.write_text(
                    json.dumps(self.history, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
        except Exception as ex:
            logger.warning("failed to save history: %s", ex)

    def _load_queue(self):
        if not self.queue_path.exists():
            return
        try:
            data = json.loads(self.queue_path.read_text(encoding="utf-8"))
            self.queue = [i if isinstance(i, dict) else {"url": i} for i in data if i]
        except Exception:
            self.queue = []

    def _save_queue(self):
        try:
            with self._lock:
                self.queue_path.write_text(
                    json.dumps(self.queue, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
        except Exception as ex:
            logger.warning("failed to save queue: %s", ex)

    def backfill_history_titles(self, progress_cb: Optional[Callable] = None) -> int:
        """Re-fetch titles for history entries that only have the URL as title.
        Returns number of entries updated. Runs synchronously; call from a thread.
        """
        updated = 0
        with self._lock:
            targets = [
                (i, h) for i, h in enumerate(self.history)
                if h.get("url") and (not h.get("title") or h.get("title") == h.get("url"))
            ]
        for idx, entry in targets:
            url = entry.get("url")
            if not url:
                continue
            try:
                info = self.downloader.get_video_info(url)
                if not info:
                    continue
                title = getattr(info, "title", None)
                if not title or title == url:
                    continue
                with self._lock:
                    if idx < len(self.history):
                        self.history[idx]["title"] = title
                        dur = getattr(info, "duration", None)
                        if dur:
                            self.history[idx]["duration"] = dur
                        uploader = getattr(info, "uploader", None) or getattr(info, "channel", None)
                        if uploader:
                            self.history[idx]["uploader"] = uploader
                        updated += 1
                if progress_cb:
                    progress_cb(updated, len(targets), title)
            except Exception as ex:
                logger.debug("backfill failed for %s: %s", url, ex)
        if updated:
            self._save_history()
        return updated

    def add(self, url: str, meta: Optional[dict] = None) -> None:
        if not url:
            return
        with self._lock:
            # Avoid duplicates (check both plain strings and dicts)
            existing = [item if isinstance(item, str) else item.get("url") for item in self.queue]
            if url in existing:
                return
            item = {"url": url, "title": url, "duration": None, "uploader": None}
            if meta:
                item.update({k: v for k, v in meta.items() if v is not None})
            self.queue.append(item)
            logger.info(f"Added to queue: {url}")
        self._save_queue()

    def update_meta(self, url: str, meta: dict) -> bool:
        """Update metadata of a pending queue item. Returns True if found."""
        with self._lock:
            for i, item in enumerate(self.queue):
                item_url = item if isinstance(item, str) else item.get("url")
                if item_url == url:
                    if isinstance(item, str):
                        self.queue[i] = {"url": url, "title": url}
                    self.queue[i].update({k: v for k, v in meta.items() if v is not None})
                    return True
        return False

    def remove(self, index: int) -> None:
        with self._lock:
            if 0 <= index < len(self.queue):
                removed = self.queue.pop(index)
                logger.info(f"Removed from queue: {removed}")
        self._save_queue()

    def clear(self) -> None:
        with self._lock:
            self.queue.clear()
        self._save_queue()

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
                    item = self.queue.pop(0)
                    url = item if isinstance(item, str) else item.get("url")
                    self.active.append(url)
                    self.current = self.active[0] if self.active else None
                self._save_queue()
                # Use pre-fetched meta if available, otherwise fetch now
                meta = {"title": url}
                if isinstance(item, dict):
                    meta.update({k: v for k, v in item.items() if k != "url" and v is not None})
                if meta.get("title") == url or not meta.get("title"):
                    try:
                        info = self.downloader.get_video_info(url)
                        if info:
                            meta = {
                                "title": getattr(info, "title", None) or url,
                                "duration": getattr(info, "duration", None),
                                "uploader": getattr(info, "uploader", None),
                            }
                    except Exception as ex:
                        logger.debug("get_video_info failed for history: %s", ex)
                        # Light fallback: extract_flat for title only
                        try:
                            from yt_dlp import YoutubeDL
                            with YoutubeDL({"quiet": True, "extract_flat": True, "skip_download": True}) as ydl:
                                flat = ydl.extract_info(url, download=False) or {}
                            if flat.get("title"):
                                meta["title"] = flat["title"]
                            if flat.get("duration"):
                                meta["duration"] = flat["duration"]
                        except Exception:
                            pass
                title_short = (meta.get("title") or url)[:60]
                if self.on_progress:
                    self.on_progress(f"正在下載: {title_short}", 0)
                try:
                    # Prefer site-based category so YouTube never lands in Bilibili
                    # Always decide category from the URL site
                    u = (url or "").lower()
                    if "youtube.com" in u or "youtu.be" in u:
                        eff_category = "YouTube"
                    elif "bilibili.com" in u or "b23.tv" in u:
                        eff_category = "Bilibili"
                    else:
                        eff_category = category or "Uncategorized"
                    # Skip if already successfully downloaded
                    already = any(h.get("url") == url and h.get("status") == "success" for h in self.history)
                    if already:
                        if self.on_progress:
                            self.on_progress(f"已下載，跳過: {(meta.get('title') or url)[:40]}", 100)
                        with self._lock:
                            self.history.append({
                                "url": url, "status": "skipped",
                                "error": "already downloaded", **meta,
                            })
                        self._save_history()
                        continue
                    self.downloader.download(url, category=eff_category, quality=quality,
                                             audio_only=audio_only, is_playlist=is_playlist,
                                             format_id=format_id)
                    # If we still only have the URL as title, try to pick it from the newest file
                    if meta.get("title") == url or not meta.get("title"):
                        try:
                            from pathlib import Path as _P
                            base = self.downloader.base_download_path
                            newest = max(
                                (p for p in base.rglob("*") if p.is_file() and not p.name.startswith(".")),
                                key=lambda p: p.stat().st_mtime,
                                default=None,
                            )
                            if newest:
                                # Strip the [id].ext suffix
                                name = newest.stem
                                if "[" in name and name.endswith("]"):
                                    name = name[:name.rfind("[")].strip()
                                if name:
                                    meta["title"] = name
                        except Exception:
                            pass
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
                finally:
                    with self._lock:
                        if url in self.active:
                            self.active.remove(url)
                        self.current = self.active[0] if self.active else None
                        done = not self.active and not self.queue
                        if done:
                            self.running = False
                    if done and self.on_progress:
                        self.on_progress("佇列完成", 100)

        for _ in range(self.workers):
            threading.Thread(target=worker, daemon=True).start()
