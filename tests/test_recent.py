"""
Unit tests for recent fixes: subtitle candidate selection,
library thumbnail extraction, queue history save, download formats,
and library layout modes.
"""

from pathlib import Path

import pytest

from ytvault.core.subtitle_select import playback_subtitle_candidates, thumbnail_url_from_filename
from ytvault.core.queue_manager import DownloadQueue
from ytvault.core.format_catalog import get_format
from ytvault.core.subtitle_select import LIBRARY_MODES, LIBRARY_THUMB, LIBRARY_GRID_RUNS


class TestSubtitleCandidates:
    def test_prefers_chinese_then_english(self):
        subs = {
            "manual": {
                "en": [{"ext": "vtt", "url": "http://en.vtt"}],
                "zh-Hant": [{"ext": "vtt", "url": "http://zh.vtt"}],
            },
            "auto": {},
        }
        langs = [lang for lang, ext, url in playback_subtitle_candidates(subs)]
        assert langs[0] == "zh-Hant"
        assert "en" in langs

    def test_skips_json3(self):
        subs = {
            "manual": {
                "en": [
                    {"ext": "json3", "url": "http://en.json"},
                    {"ext": "vtt", "url": "http://en.vtt"},
                ],
            },
            "auto": {},
        }
        items = list(playback_subtitle_candidates(subs))
        assert all(ext in ("vtt", "srt") for _, ext, _ in items)
        assert items[0][2] == "http://en.vtt"

    def test_manual_before_auto(self):
        subs = {
            "manual": {"en": [{"ext": "vtt", "url": "http://manual.vtt"}]},
            "auto": {"en": [{"ext": "vtt", "url": "http://auto.vtt"}]},
        }
        items = list(playback_subtitle_candidates(subs))
        assert items[0][2] == "http://manual.vtt"

    def test_empty(self):
        assert list(playback_subtitle_candidates({"manual": {}, "auto": {}})) == []


class TestThumbnailUrl:
    def test_extracts_youtube_id(self):
        p = Path("FreeCAD 26.3 is Finally OUT [XMDhQM24Y90].webm")
        url = thumbnail_url_from_filename(p)
        assert url == "https://i.ytimg.com/vi/XMDhQM24Y90/mqdefault.jpg"

    def test_no_id_returns_none(self):
        p = Path("random video.mp4")
        assert thumbnail_url_from_filename(p) is None

    def test_short_id_ignored(self):
        p = Path("clip [abc].mp4")
        assert thumbnail_url_from_filename(p) is None


class TestQueueHistory:
    def test_save_and_load(self, tmp_path):
        hist = tmp_path / "history.json"
        q = DownloadQueue(downloader=None, history_path=hist)
        q.history.append({"url": "https://youtu.be/abc", "title": "Test", "status": "success"})
        q._save_history()
        q2 = DownloadQueue(downloader=None, history_path=hist)
        assert len(q2.history) == 1
        assert q2.history[0]["title"] == "Test"

    def test_save_creates_parent(self, tmp_path):
        hist = tmp_path / "sub" / "history.json"
        q = DownloadQueue(downloader=None, history_path=hist)
        q.history.append({"url": "u", "status": "failed"})
        q._save_history()
        assert hist.exists()


class TestDownloadMenuFormats:
    """Formats offered by the player download popup must exist."""

    def test_video_presets(self):
        for fid in ("1080", "720", "480", "360"):
            fmt = get_format(fid)
            assert fmt.id == fid
            assert fmt.audio_only is False

    def test_audio_presets(self):
        for fid in ("mp3", "flac"):
            fmt = get_format(fid)
            assert fmt.audio_only is True

    def test_script_preset(self):
        fmt = get_format("script")
        assert fmt.id == "script"


class TestLibraryLayout:
    def test_six_modes(self):
        assert len(LIBRARY_MODES) == 6
        assert ("list", "small") in LIBRARY_MODES
        assert ("grid", "large") in LIBRARY_MODES

    def test_thumb_sizes_increase(self):
        assert LIBRARY_THUMB["small"][0] < LIBRARY_THUMB["medium"][0] < LIBRARY_THUMB["large"][0]
        assert LIBRARY_THUMB["large"][0] >= 480

    def test_grid_columns(self):
        assert LIBRARY_GRID_RUNS["small"] == 4
        assert LIBRARY_GRID_RUNS["medium"] == 3
        assert LIBRARY_GRID_RUNS["large"] == 2
