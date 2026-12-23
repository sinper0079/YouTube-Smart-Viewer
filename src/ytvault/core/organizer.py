"""
Organizer: manage folders, categories, and library.
"""

from pathlib import Path
from typing import List, Dict
import json
import logging

logger = logging.getLogger(__name__)

DEFAULT_CATEGORIES: Dict[str, str] = {
    "Tutorial": "教學",
    "Gameplay": "遊戲",
    "Bilibili": "Bilibili 影片",
}


class Organizer:
    """Handles categorization and folder management for saved videos."""

    def __init__(self, base_path: Path):
        self.base_path = Path(base_path)
        self.base_path.mkdir(parents=True, exist_ok=True)
        self.categories_file = self.base_path / "categories.json"
        self.categories: Dict[str, str] = self._load_categories()

    def _load_categories(self) -> Dict[str, str]:
        if self.categories_file.exists():
            try:
                return json.loads(self.categories_file.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return dict(DEFAULT_CATEGORIES)

    def save_categories(self) -> None:
        self.categories_file.write_text(json.dumps(self.categories, indent=2, ensure_ascii=False), encoding="utf-8")

    def add_category(self, name: str, description: str = "") -> None:
        """Add a custom category/folder."""
        safe_name = "".join(c for c in name if c.isalnum() or c in " -_").strip()
        if safe_name:
            self.categories[safe_name] = description
            (self.base_path / safe_name).mkdir(exist_ok=True)
            self.save_categories()

    def list_categories(self) -> List[str]:
        """List all category folders (existing + defined)."""
        folders = [d.name for d in self.base_path.iterdir() if d.is_dir() and not d.name.startswith(".")]
        return sorted(set(folders + list(self.categories.keys())))

    def list_videos_in_category(self, category: str) -> List[Path]:
        """List downloaded files in a category."""
        cat_path = self.base_path / category
        if not cat_path.exists():
            return []
        return sorted([p for p in cat_path.iterdir() if p.is_file() and not p.name.startswith(".")], key=lambda p: p.stat().st_mtime, reverse=True)

    def get_category_for_channel(self, channel: str) -> str:
        """Default category name from channel."""
        return "".join(c for c in channel if c.isalnum() or c in " -_").strip() or "Unknown"
