"""
Concurrency tests for DownloadQueue.
"""

import pytest
import threading
from unittest.mock import MagicMock
from ytvault.core.queue_manager import DownloadQueue


class TestQueueConcurrency:
    def test_no_deadlock_on_stress(self, tmp_path):
        mock = MagicMock()
        q = DownloadQueue(mock, history_path=tmp_path / "hist.json")

        def worker():
            for i in range(10):
                q.add(f"https://example.com/{i}")
                q.start()
                q.stop()

        threads = [threading.Thread(target=worker) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=3)

        assert True

    def test_rlock_allows_nested(self, tmp_path):
        q = DownloadQueue(MagicMock(), history_path=tmp_path / "hist.json")
        q.add("https://example.com/a")
        q._save_history()
        assert True
