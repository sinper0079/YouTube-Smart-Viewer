"""
Library view controls.
"""

import flet as ft
from pathlib import Path
from typing import Callable, List


def build_library_view(
    files: List[Path],
    on_play: Callable,
    on_delete: Callable,
    on_search: Callable,
) -> ft.Column:
    search_field = ft.TextField(
        label="搜尋",
        hint_text="檔案名稱...",
        on_change=lambda e: on_search(e.control.value),
        expand=True,
    )
    list_view = ft.ListView(expand=True, spacing=4)
    for p in files[:30]:
        size_mb = p.stat().st_size / (1024 * 1024)
        list_view.controls.append(
            ft.ListTile(
                title=ft.Text(p.name, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                subtitle=ft.Text(f"{size_mb:.1f} MB"),
                trailing=ft.Row([
                    ft.IconButton(ft.icons.PLAY_ARROW, on_click=lambda e, path=p: on_play(path)),
                    ft.IconButton(ft.icons.DELETE, on_click=lambda e, path=p: on_delete(path)),
                ], tight=True),
            )
        )
    return ft.Column([
        ft.Text("已下載", size=18, weight=ft.FontWeight.BOLD),
        search_field,
        list_view,
    ], expand=True)
