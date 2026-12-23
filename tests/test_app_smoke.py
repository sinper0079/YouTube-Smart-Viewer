"""Smoke checks that the UI class defines the methods it wires up.

These do not start Flet. They catch missing methods like _on_download
that unit tests of pure helpers would miss.
"""

import ast
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "src" / "ytvault" / "ui" / "app.py"

REQUIRED = [
    "_on_download",
    "_on_download_subs",
    "_on_stream",
    "_on_add_queue",
    "_play_local",
    "_on_library_delete",
    "_on_library_search",
    "_rebuild_library_view",
    "_refresh_queue",
    "_record_download",
    "play_url",
]


def _method_names():
    tree = ast.parse(APP.read_text(encoding="utf-8"))
    return {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef)
    }


class TestAppMethodsExist:
    def test_required_methods(self):
        names = _method_names()
        missing = [m for m in REQUIRED if m not in names]
        assert not missing, f"missing methods: {missing}"

    def test_on_download_is_defined(self):
        assert "_on_download" in _method_names()
