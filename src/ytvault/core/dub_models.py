"""
Data models for dubbing pipeline.
"""

from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any
from pathlib import Path


@dataclass
class TranscriptSegment:
    """A single timed transcript segment from STT."""
    start: float          # seconds
    end: float
    text: str
    language: Optional[str] = None
    translated_text: Optional[str] = None

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass
class DubbingConfig:
    """Configuration for a dubbing job."""
    source_language: str = "auto"          # auto / zh / en / yue ...
    target_language: str = "en"
    llm_base_url: str = "http://localhost:1234/v1"   # LM Studio default
    llm_model: str = "qwen2.5-7b-instruct"
    llm_api_key: str = "lm-studio"
    whisper_model: str = "base"            # tiny / base / small / medium / large-v3
    tts_voice: str = "en-US-AriaNeural"    # Edge-TTS voice
    tts_engine: str = "edge"                 # "edge" or "qwen3"
    max_seconds: Optional[int] = None        # None = whole video; set to preview a long one
    voice_clone_ref_audio: Optional[Path] = None  # for Qwen3-TTS cloning
    voice_clone_ref_text: Optional[str] = None
    output_dir: Optional[Path] = None
    keep_original_bgm: bool = False        # future: Demucs


@dataclass
class DubbingResult:
    """Result of a complete dubbing job."""
    video_path: Path
    audio_path: Optional[Path] = None
    transcript: List[TranscriptSegment] = field(default_factory=list)
    dubbed_video_path: Optional[Path] = None
    srt_path: Optional[Path] = None
    status: str = "pending"
    error: Optional[str] = None
