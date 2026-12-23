"""
Additional unit tests with mocks.
"""

import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch
from ytvault.core.queue_manager import DownloadQueue
from ytvault.core.library import LibraryManager
from ytvault.core.organizer import Organizer


class TestDownloadQueueMock:
    def test_process_success(self, tmp_path):
        mock_downloader = MagicMock()
        mock_downloader.download.return_value = tmp_path / "video.mp4"
        progress = []

        q = DownloadQueue(mock_downloader, on_progress=lambda m, p: progress.append((m, p)),
                          history_path=tmp_path / "hist.json")
        q.add("https://example.com/video")
        q.start(category="Test")

        import time
        time.sleep(0.3)

        assert mock_downloader.download.called
        assert any("完成" in str(p) or "佇列" in str(p) for p in progress)


class TestLibrary:
    def test_list_and_search(self, tmp_path):
        (tmp_path / "a.mp4").write_text("dummy")
        (tmp_path / "b.mp3").write_text("dummy")
        (tmp_path / "Tutorial").mkdir()
        (tmp_path / "Tutorial" / "c.mp4").write_text("dummy")

        lib = LibraryManager(tmp_path)
        files = lib.list_files()
        assert len(files) >= 2

        results = lib.search("a")
        assert any("a.mp4" in str(p) for p in results)

    def test_delete(self, tmp_path):
        f = tmp_path / "del.mp4"
        f.write_text("x")
        lib = LibraryManager(tmp_path)
        assert lib.delete(f) is True
        assert not f.exists()


class TestOrganizer:
    def test_default_categories(self, tmp_path):
        org = Organizer(tmp_path)
        cats = org.list_categories()
        assert "Tutorial" in cats
        assert "Gameplay" in cats
        assert "Bilibili" in cats
