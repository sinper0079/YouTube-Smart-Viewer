"""
Basic unit tests for core modules.
"""

import pytest
from pathlib import Path
from ytvault.config import Config
from ytvault.core.queue_manager import DownloadQueue
from ytvault.core.models import VideoInfo, DownloadProgress


class TestConfig:
    def test_default_values(self, tmp_path):
        cfg = Config(config_path=tmp_path / "config.json")
        assert cfg.llm_base_url == "http://localhost:1234/v1"
        assert cfg.tts_engine == "edge"

    def test_persistence(self, tmp_path):
        path = tmp_path / "config.json"
        cfg = Config(config_path=path)
        cfg.llm_model = "test-model"
        cfg2 = Config(config_path=path)
        assert cfg2.llm_model == "test-model"


class TestDownloadQueue:
    def test_add_remove(self, tmp_path):
        q = DownloadQueue(downloader=None, history_path=tmp_path / "hist.json")
        q.add("https://example.com/1")
        q.add("https://example.com/2")
        assert len(q.queue) == 2
        q.remove(0)
        assert len(q.queue) == 1

    def test_stop(self, tmp_path):
        q = DownloadQueue(downloader=None, history_path=tmp_path / "hist.json")
        q.running = True
        q.stop()
        assert q.running is False


class TestModels:
    def test_video_info_basic(self):
        info = VideoInfo(
            id="abc",
            title="Test",
            channel="Chan",
            duration=120,
            thumbnail=None,
        )
        assert info.title == "Test"
