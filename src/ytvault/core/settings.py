"""
User settings model, inspired by smart-tubemate.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional


@dataclass
class UserSettings:
    """Persistent user settings for download and app behavior."""
    # Download
    speed_profile: str = "balanced"          # fast / balanced / safe
    sponsorblock: str = ""                   # e.g. "sponsor,intro" or empty
    rate_limit: str = ""                     # e.g. "2M"
    output_template: str = "%(title)s [%(id)s].%(ext)s"
    concurrent_fragments: int = 8
    use_aria2c: bool = False
    extra_args: str = ""
    allow_playlist: bool = False
    skip_duplicates: bool = False
    # Paths
    base_download_path: str = ""
    cookiefile: str = ""
    # Dubbing / LLM
    llm_base_url: str = "http://localhost:1234/v1"
    llm_model: str = "qwen2.5-7b-instruct"
    tts_engine: str = "edge"
    tts_voice: str = "en-US-AriaNeural"
    # UI
    dark_mode: bool = False
    quick_format: str = "best"
    auto_check_interval: int = 30             # minutes between subscription checks
    interests: List[str] = field(default_factory=list)   # home poster interests / topics

    def to_dict(self) -> dict:
        return {
            "speed_profile": self.speed_profile,
            "sponsorblock": self.sponsorblock,
            "rate_limit": self.rate_limit,
            "output_template": self.output_template,
            "concurrent_fragments": self.concurrent_fragments,
            "use_aria2c": self.use_aria2c,
            "extra_args": self.extra_args,
            "allow_playlist": self.allow_playlist,
            "skip_duplicates": self.skip_duplicates,
            "base_download_path": self.base_download_path,
            "cookiefile": self.cookiefile,
            "llm_base_url": self.llm_base_url,
            "llm_model": self.llm_model,
            "tts_engine": self.tts_engine,
            "tts_voice": self.tts_voice,
            "dark_mode": self.dark_mode,
            "quick_format": self.quick_format,
            "auto_check_interval": self.auto_check_interval,
            "interests": list(self.interests or []),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "UserSettings":
        kwargs = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        if "interests" in kwargs and not isinstance(kwargs["interests"], list):
            kwargs["interests"] = []
        return cls(**kwargs)
