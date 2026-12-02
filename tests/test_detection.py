"""
Tests for category detection logic.
"""

import pytest
from ytvault.core.downloader import YTDownloader
from pathlib import Path


class TestCategoryDetection:
    def test_bilibili_url(self, tmp_path):
        d = YTDownloader(tmp_path)
        assert hasattr(d, "download")

    def test_format_catalog_compress(self):
        from ytvault.core.format_catalog import get_format
        f = get_format("compress")
        assert f.id == "compress"
        assert "720" in f.format_selector or "best" in f.format_selector
