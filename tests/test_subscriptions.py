"""
Unit tests for core modules that don't require full app.
"""

import pytest
from pathlib import Path
from ytvault.core.settings import UserSettings
from ytvault.core.format_catalog import get_format, PRESETS
from ytvault.core.subscriptions import SubscriptionManager


class TestSettings:
    def test_defaults(self):
        s = UserSettings()
        assert s.tts_engine == "edge"
        assert s.auto_check_interval == 30
        assert s.speed_profile == "balanced"

    def test_to_dict(self):
        s = UserSettings(llm_model="test")
        d = s.to_dict()
        assert d["llm_model"] == "test"
        assert "auto_check_interval" in d


class TestFormatCatalog:
    def test_presets(self):
        assert len(PRESETS) >= 5
        assert get_format("1080").id == "1080"
        assert get_format("unknown").id == "bv*+ba/b"


class TestSubscriptions:
    def test_add_remove(self, tmp_path):
        mgr = SubscriptionManager(config_path=tmp_path / "subs.json")
        assert mgr.add("https://youtube.com/@test", "Test") is True
        assert mgr.add("https://youtube.com/@test", "Test") is False
        assert len(mgr.list_all()) == 1
        assert mgr.remove("https://youtube.com/@test") is True
        assert len(mgr.list_all()) == 0

    def test_auto_download(self, tmp_path):
        mgr = SubscriptionManager(config_path=tmp_path / "subs.json")
        mgr.add("https://youtube.com/@a", "A")
        mgr.set_auto_download("https://youtube.com/@a", True)
        pending = mgr.get_pending()
        assert len(pending) == 1
        assert pending[0]["auto_download"] is True
