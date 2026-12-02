"""
Core package init.
"""

from .downloader import YTDownloader
from .streamer import YTStreamer
from .organizer import Organizer
from .models import VideoInfo, DownloadProgress
from .dub_models import TranscriptSegment, DubbingConfig, DubbingResult
from .dubber import Dubber
from .queue_manager import DownloadQueue
from .settings import UserSettings
from .format_catalog import FormatOption, PRESETS, get_format
from .library import LibraryManager
from .subscriptions import SubscriptionManager

__all__ = [
    "YTDownloader",
    "YTStreamer",
    "Organizer",
    "VideoInfo",
    "DownloadProgress",
    "TranscriptSegment",
    "DubbingConfig",
    "DubbingResult",
    "Dubber",
    "DownloadQueue",
    "UserSettings",
    "FormatOption",
    "PRESETS",
    "get_format",
    "LibraryManager",
    "SubscriptionManager",
]
