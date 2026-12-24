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
    FormatOption("bv*+ba/b", "最佳 (自動)", "bv*+ba/b", False, "最高畫質自動合併"),
    FormatOption("4k", "4K / 2160p", "bestvideo[height<=2160]+bestaudio/best[height<=2160]/best", False),
    FormatOption("1080", "1080p (Full HD)", "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best", False),
    FormatOption("720", "720p (HD)", "bestvideo[height<=720]+bestaudio/best[height<=720]/best", False),
    FormatOption("480", "480p", "bestvideo[height<=480]+bestaudio/best[height<=480]/best", False),
    FormatOption("360", "360p", "bestvideo[height<=360]+bestaudio/best[height<=360]/best", False),
    FormatOption("240", "240p", "bestvideo[height<=240]+bestaudio/best[height<=240]/best", False),
    FormatOption("mp3", "純音軌 (MP3)", "bestaudio/best", True, "轉換為 MP3"),
    FormatOption("flac", "純音軌 (FLAC 無損)", "bestaudio/best", True, "無損音頻"),
    FormatOption("script", "字幕 / 文字稿", "bestaudio/best", False, "下載字幕"),
    FormatOption("compress", "壓縮 (720p)", "bestvideo[height<=720]+bestaudio/best[height<=720]/best", False, "較細檔案"),
]


def get_format(format_id: str) -> FormatOption:
    for f in PRESETS:
        if f.id == format_id:
            return f
    return PRESETS[0]
