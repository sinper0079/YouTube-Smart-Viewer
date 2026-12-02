"""
Library manager for downloaded files.
"""

from pathlib import Path
from typing import List, Optional
import logging

logger = logging.getLogger(__name__)


class LibraryManager:
    """Manages the local library of downloaded files."""

    def __init__(self, base_path: Path):
        self.base_path = Path(base_path)

    def list_files(self, category: Optional[str] = None, limit: int = 50) -> List[Path]:
        """List video/audio files, optionally filtered by category folder."""
        search_root = self.base_path / category if category else self.base_path
        if not search_root.exists():
            return []
        files = []
        for ext in ("*.mp4", "*.mkv", "*.webm", "*.mp3", "*.flac", "*.m4a"):
            files.extend(search_root.rglob(ext))
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return files[:limit]

    def search(self, query: str, limit: int = 30) -> List[Path]:
        """Simple filename search."""
        q = query.lower()
        results = []
        for f in self.list_files(limit=200):
            if q in f.name.lower():
                results.append(f)
                if len(results) >= limit:
                    break
        return results

    def delete(self, path: Path) -> bool:
        try:
            path.unlink()
            return True
        except Exception as e:
            logger.error(f"Delete failed: {e}")
            return False

    def get_size_mb(self, path: Path) -> float:
        try:
            return path.stat().st_size / (1024 * 1024)
        except Exception:
            return 0.0
