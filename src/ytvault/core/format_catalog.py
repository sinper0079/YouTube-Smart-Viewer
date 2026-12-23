"""
Format catalog for common download presets.
"""

from dataclasses import dataclass
from typing import List


@dataclass
class FormatOption:
    id: str
    label: str
    format_selector: str
    audio_only: bool = False
    description: str = ""


PRESETS: List[FormatOption] = [
    FormatOption("best", "最佳 (自動)", "bestvideo+bestaudio/best", False, "最高畫質自動合併"),
    FormatOption("4k", "4K / 2160p", "bestvideo[height<=2160]+bestaudio/best", False),
    FormatOption("1080", "1080p", "bestvideo[height<=1080]+bestaudio/best", False),
    FormatOption("720", "720p", "bestvideo[height<=720]+bestaudio/best", False),
    FormatOption("mp3", "僅音頻 MP3", "bestaudio/best", True, "轉換為 MP3"),
    FormatOption("flac", "僅音頻 FLAC", "bestaudio/best", True, "無損音頻"),
    FormatOption("script", "字幕 / 文字稿", "bestaudio/best", False, "下載字幕"),
    FormatOption("compress", "壓縮 (720p)", "bestvideo[height<=720]+bestaudio/best[height<=720]/best", False, "較細檔案"),
]


def get_format(format_id: str) -> FormatOption:
    for f in PRESETS:
        if f.id == format_id:
            return f
    return PRESETS[0]
