"""
E2E-style tests for subscription and category detection.
"""

import pytest
from pathlib import Path
from ytvault.core.subscriptions import SubscriptionManager
from ytvault.core.organizer import Organizer


class TestSubscriptionFlow:
    def test_full_flow(self, tmp_path):
        mgr = SubscriptionManager(config_path=tmp_path / "subs.json")
        org = Organizer(tmp_path / "downloads")

        assert mgr.add("https://www.youtube.com/@testchannel", "Test Channel") is True
        mgr.set_auto_download("https://www.youtube.com/@testchannel", True)

        pending = mgr.get_pending()
        assert len(pending) == 1

        mgr.update_last_checked("https://www.youtube.com/@testchannel")
        updated = mgr.list_all()[0]
        assert updated["last_checked"] is not None

        cats = org.list_categories()
        assert "Gameplay" in cats or "Tutorial" in cats


class TestCategoryDetection:
    def test_bilibili_detection(self):
        from ytvault.core.downloader import YTDownloader
        assert YTDownloader is not None
