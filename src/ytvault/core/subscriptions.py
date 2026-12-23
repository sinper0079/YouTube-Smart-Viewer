"""
Subscription manager for channels.
"""

from pathlib import Path
from typing import List, Dict, Optional
import json
import logging
from datetime import datetime

logger = logging.getLogger(__name__)


class SubscriptionManager:
    """Manages subscribed channels and new video checks."""

    def __init__(self, config_path: Optional[Path] = None):
        self.path = config_path or Path.home() / ".ytvault" / "subscriptions.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._recent: List[Dict] = []
        self.subscriptions: List[Dict] = self._load()

    def _load(self) -> List[Dict]:
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return data
                if isinstance(data, dict):
                    self._recent = data.get("recent", [])
                    return data.get("subscriptions", [])
            except Exception:
                return []
        return []

    def _save(self):
        data = {"subscriptions": self.subscriptions, "recent": getattr(self, "_recent", [])}
        self.path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")

    def add(self, channel_url: str, channel_name: str = "") -> bool:
        if any(s["url"] == channel_url for s in self.subscriptions):
            return False
        self.subscriptions.append({
            "url": channel_url,
            "name": channel_name or channel_url,
            "added": datetime.now().isoformat(),
            "last_checked": None,
            "auto_download": False,
        })
        self._save()
        return True

    def remove(self, channel_url: str) -> bool:
        before = len(self.subscriptions)
        self.subscriptions = [s for s in self.subscriptions if s["url"] != channel_url]
        if len(self.subscriptions) < before:
            self._save()
            return True
        return False

    def list_all(self) -> List[Dict]:
        return self.subscriptions

    def set_auto_download(self, channel_url: str, enabled: bool):
        for s in self.subscriptions:
            if s["url"] == channel_url:
                s["auto_download"] = enabled
                self._save()
                break

    def update_last_checked(self, channel_url: str):
        for s in self.subscriptions:
            if s["url"] == channel_url:
                s["last_checked"] = datetime.now().isoformat()
                self._save()
                break

    def get_pending(self) -> List[Dict]:
        return [s for s in self.subscriptions if s.get("auto_download")]

    def add_recent(self, url: str, title: str = ""):
        recent = getattr(self, "_recent", [])
        recent = [{"url": url, "title": title}] + [r for r in recent if r.get("url") != url]
        self._recent = recent[:10]
        self._save()

    def get_recent(self) -> list:
        return getattr(self, "_recent", [])

    def clear_recent(self):
        self._recent = []
        self._save()

    def check_new_videos(self, downloader, notifier, limit: int = 3) -> list:
        from yt_dlp import YoutubeDL
        new_items = []
        for sub in self.subscriptions:
            if not sub.get("auto_download"):
                continue
            try:
                ydl_opts = {"quiet": True, "extract_flat": True, "playlistend": limit}
                with YoutubeDL(ydl_opts) as ydl:
                    info = ydl.extract_info(sub["url"], download=False)
                    entries = info.get("entries", []) if info else []
                    for entry in entries[:limit]:
                        vid_url = entry.get("url") or entry.get("webpage_url")
                        if vid_url and not any(h.get("url") == vid_url for h in new_items):
                            new_items.append({
                                "url": vid_url,
                                "title": entry.get("title", "Unknown"),
                                "channel": sub.get("name", ""),
                            })
            except Exception as e:
                logger.warning(f"Check failed for {sub['url']}: {e}")
        return new_items
