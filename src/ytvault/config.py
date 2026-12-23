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
                data = json.loads(self.config_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    merged = self._defaults()
                    merged.update(data)
                    return merged
            except Exception:
                pass
        return self._defaults()

    def _defaults(self) -> dict:
        return {
            "base_download_path": str(self.DEFAULT_BASE),
            "default_quality": "best",
            "prefer_audio_format": "mp3",
            "llm_base_url": "http://localhost:1234/v1",
            "llm_model": "qwen2.5-7b-instruct",
            "tts_engine": "edge",
            "cookies_path": "",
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

    def _get(self, key: str):
        return self.data.get(key, self._defaults().get(key))

    def _set(self, key: str, value) -> None:
        self.data[key] = value
        self.save()

    @property
    def llm_base_url(self) -> str:
        return self._get("llm_base_url")

    @llm_base_url.setter
    def llm_base_url(self, value: str) -> None:
        self._set("llm_base_url", value)

    @property
    def llm_model(self) -> str:
        return self._get("llm_model")

    @llm_model.setter
    def llm_model(self, value: str) -> None:
        self._set("llm_model", value)

    @property
    def tts_engine(self) -> str:
        return self._get("tts_engine")

    @tts_engine.setter
    def tts_engine(self, value: str) -> None:
        self._set("tts_engine", value)

    @property
    def cookies_path(self) -> str:
        return self._get("cookies_path")

    @cookies_path.setter
    def cookies_path(self, value: str) -> None:
        self._set("cookies_path", str(value) if value else "")

    @property
    def user_settings(self):
        """UserSettings stored under the 'user_settings' key."""
        from ytvault.core.settings import UserSettings
        raw = self.data.get("user_settings")
        settings = UserSettings.from_dict(raw) if isinstance(raw, dict) else UserSettings()
        if not settings.llm_base_url:
            settings.llm_base_url = self.llm_base_url
        return settings

    @user_settings.setter
    def user_settings(self, settings) -> None:
        self.data["user_settings"] = settings.to_dict()
        # Keep legacy flat keys in sync
        self.data["llm_base_url"] = settings.llm_base_url
        self.data["llm_model"] = settings.llm_model
        self.data["tts_engine"] = settings.tts_engine
        self.data["cookies_path"] = settings.cookiefile
        self.save()
