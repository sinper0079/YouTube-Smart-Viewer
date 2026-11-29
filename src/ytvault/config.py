"""
Configuration management.
"""

from pathlib import Path
from typing import Optional
import json
import os


class Config:
    """App configuration, persisted to JSON."""

    DEFAULT_BASE = Path.home() / "YTVault"

    def __init__(self, config_path: Optional[Path] = None):
        self.config_path = config_path or (Path.home() / ".ytvault" / "config.json")
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.data = self._load()

    def _load(self) -> dict:
        if self.config_path.exists():
            try:
                return json.loads(self.config_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {
            "base_download_path": str(self.DEFAULT_BASE),
            "default_quality": "best",
            "prefer_audio_format": "mp3",
        }

    def save(self) -> None:
        self.config_path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")

    @property
    def base_download_path(self) -> Path:
        return Path(self.data.get("base_download_path", self.DEFAULT_BASE))

    @base_download_path.setter
    def base_download_path(self, path: Path) -> None:
        self.data["base_download_path"] = str(path)
        self.save()

    @property
    def default_quality(self) -> str:
        return self.data.get("default_quality", "best")
