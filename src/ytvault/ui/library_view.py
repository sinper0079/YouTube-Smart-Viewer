"""
Library view controls.
"""

import re
import flet as ft
from pathlib import Path
from typing import Callable, List

# Image fit enum differs across Flet versions
_IMAGE_FIT = getattr(ft, "ImageFit", None) or getattr(ft, "BoxFit", None)
_FIT_COVER = getattr(_IMAGE_FIT, "COVER", None) if _IMAGE_FIT else None

# Works on both Flet 0.x (ft.icons) and Flet 1.x (ft.Icons)
ICONS = ft.Icons if hasattr(ft, "Icons") else ft.icons

_YT_ID_RE = re.compile(r"\[([A-Za-z0-9_-]{11})\]")


def _thumbnail_url(path: Path) -> str | None:
    """Return a YouTube thumbnail URL if the filename contains a video ID."""
    m = _YT_ID_RE.search(path.stem)
    if m:
        return f"https://i.ytimg.com/vi/{m.group(1)}/mqdefault.jpg"
    return None


def _file_row(p: Path, on_play: Callable, on_delete: Callable) -> ft.Control:
    try:
        size_mb = p.stat().st_size / (1024 * 1024)
    except OSError:
        size_mb = 0.0
    thumb = _thumbnail_url(p)
    leading = (
        ft.Image(src=thumb, width=120, height=68, fit=_FIT_COVER, border_radius=6)
        if thumb
        else ft.Icon(ICONS.VIDEO_FILE if hasattr(ICONS, "VIDEO_FILE") else ICONS.MOVIE, size=40)
    )
    return ft.Container(
        content=ft.Row(
            [
                leading,
                ft.Column(
                    [
                        ft.Text(p.name, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS, size=14),
                        ft.Text(f"{size_mb:.1f} MB", size=12, color=ft.Colors.GREY_400 if hasattr(ft, "Colors") else ft.colors.GREY_400),
                    ],
                    expand=True,
                    spacing=2,
                ),
                ft.IconButton(ICONS.PLAY_ARROW, on_click=lambda e, path=p: on_play(path)),
                ft.IconButton(ICONS.DELETE, on_click=lambda e, path=p: on_delete(path)),
            ],
            alignment=ft.MainAxisAlignment.START,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=10,
        ),
        padding=ft.padding.symmetric(vertical=6, horizontal=4),
        border=ft.border.only(bottom=ft.BorderSide(1, ft.Colors.with_opacity(0.12, ft.Colors.WHITE) if hasattr(ft, "Colors") else ft.colors.with_opacity(0.12, ft.colors.WHITE))),
    )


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
    list_view = ft.ListView(expand=True, spacing=2)
    for p in files[:30]:
        list_view.controls.append(_file_row(p, on_play, on_delete))
    return ft.Column([
        ft.Text("已下載", size=18, weight=ft.FontWeight.BOLD),
        search_field,
        list_view,
    ], expand=True)