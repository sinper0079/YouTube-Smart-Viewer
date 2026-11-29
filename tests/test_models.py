# Example unit test skeleton

import pytest
from pathlib import Path
from ytvault.core.models import VideoInfo

def test_video_info_from_dict():
    info = {
        "id": "test123",
        "title": "Test Video",
        "uploader": "Test Channel",
        "webpage_url": "https://youtube.com/watch?v=test123",
    }
    vi = VideoInfo.from_yt_dlp(info)
    assert vi.id == "test123"
    assert vi.title == "Test Video"
    assert vi.channel == "Test Channel"
