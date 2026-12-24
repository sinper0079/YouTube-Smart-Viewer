"""
Library view controls.

Supports list / grid layout and small / medium / large thumbnails.
A button in the top-right cycles the arrangement.
"""

import flet as ft
from pathlib import Path
from typing import Callable, List

ICONS = ft.Icons if hasattr(ft, "Icons") else ft.icons

_IMAGE_FIT = getattr(ft, "ImageFit", None) or getattr(ft, "BoxFit", None)
_FIT_COVER = getattr(_IMAGE_FIT, "COVER", None) if _IMAGE_FIT else None

from ytvault.core.subtitle_select import (
    thumbnail_url_from_filename as _thumbnail_url,
    LIBRARY_MODES as _MODES,
    LIBRARY_THUMB as _THUMB,
    LIBRARY_GRID_RUNS as _GRID_RUNS,
)


def _thumb(path: Path, w: int, h: int) -> ft.Control:
    url = _thumbnail_url(path)
    if url:
        kw = {"src": url, "width": w, "height": h}
        if _FIT_COVER is not None:
            kw["fit"] = _FIT_COVER
        return ft.Image(**kw)
    icon = ICONS.MOVIE if hasattr(ICONS, "MOVIE") else ICONS.PLAY_ARROW
    return ft.Icon(icon, size=min(w, h) // 2)


def _size_mb(p: Path) -> float:
    try:
        return p.stat().st_size / (1024 * 1024)
    except OSError:
        return 0.0


def _list_item(p: Path, on_play, on_delete, size: str) -> ft.Control:
    w, h = _THUMB[size]
    return ft.Container(
        content=ft.Row(
            [
                _thumb(p, w, h),
                ft.Column(
                    [
                        ft.Text(p.name, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS, size=14),
                        ft.Text(f"{_size_mb(p):.1f} MB", size=12),
                    ],
                    expand=True,
                    spacing=2,
                ),
                ft.IconButton(ICONS.PLAY_ARROW, on_click=lambda e, path=p: on_play(path)),
                ft.IconButton(ICONS.DELETE, on_click=lambda e, path=p: on_delete(path)),
            ],
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=10,
        ),
        padding=6,
    )


def _grid_item(p: Path, on_play, on_delete, size: str) -> ft.Control:
    # Cell width is the thumbnail. Text wraps under it and does not widen the cell.
    h = {"small": 140, "medium": 200, "large": 280}.get(size, 200)
    thumb = _thumbnail_url(p)
    if thumb:
        img_kw = {"src": thumb, "expand": True, "height": h}
        if _FIT_COVER is not None:
            img_kw["fit"] = _FIT_COVER
        image = ft.Image(**img_kw)
    else:
        image = ft.Container(height=h, bgcolor="#222222", alignment=ft.Alignment.CENTER,
                             content=ft.Icon(ICONS.MOVIE if hasattr(ICONS, "MOVIE") else ICONS.PLAY_ARROW))
    return ft.Container(
        expand=True,
        content=ft.Column(
            [
                ft.Stack(
                    [
                        image,
                        ft.Container(
                            content=ft.IconButton(ICONS.PLAY_ARROW, icon_color="white",
                                                   on_click=lambda e, path=p: on_play(path)),
                            alignment=ft.Alignment.CENTER,
                        ),
                    ],
                    height=h,
                    expand=True,
                ),
                ft.Text(p.name, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS, size=12, no_wrap=False),
                ft.Row(
                    [
                        ft.Text(f"{_size_mb(p):.1f} MB", size=11),
                        ft.IconButton(ICONS.DELETE, icon_size=16, on_click=lambda e, path=p: on_delete(path)),
                    ],
                    spacing=0,
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                ),
            ],
            spacing=4,
            tight=True,
        ),
        padding=4,
    )


def build_library_view(
    files: List[Path],
    on_play: Callable,
    on_delete: Callable,
    on_search: Callable,
    layout: str = "list",
    size: str = "medium",
    on_mode_change: Callable = None,
    mobile: bool = False,
) -> ft.Column:
    search_field = ft.TextField(
        label="搜尋",
        hint_text="檔案名稱...",
        on_change=lambda e: on_search(e.control.value),
        expand=True,
    )

    def toggle_layout(_e=None):
        if on_mode_change:
            on_mode_change("grid" if layout == "list" else "list", size)

    def cycle_size(_e=None):
        if on_mode_change:
            order = ["small", "medium", "large"]
            nxt = order[(order.index(size) + 1) % 3] if size in order else "medium"
            on_mode_change(layout, nxt)

    size_label = {"small": "細", "medium": "中", "large": "大"}.get(size, size)
    layout_btn = ft.IconButton(
        ICONS.GRID_VIEW if hasattr(ICONS, "GRID_VIEW") and layout == "list" else (ICONS.VIEW_LIST if hasattr(ICONS, "VIEW_LIST") else ICONS.LIST),
        tooltip="切換列表 / 格仔",
        on_click=toggle_layout,
    )
    size_btn = ft.TextButton(size_label, tooltip="切換大 / 中 / 細", on_click=cycle_size)

    shown = files[:40]
    items = []
    if layout == "grid":
        runs = _GRID_RUNS.get(size, 2)
        if mobile:
            runs = {"large": 1, "medium": 2, "small": 2}.get(size, 2)
        row = []
        for p in shown:
            row.append(_grid_item(p, on_play, on_delete, size))
            if len(row) == runs:
                items.append(ft.Row(row, spacing=8, expand=True))
                row = []
        if row:
            # Pad so the last row still shares width evenly
            while len(row) < runs:
                row.append(ft.Container(expand=True))
            items.append(ft.Row(row, spacing=8, expand=True))
    else:
        for p in shown:
            items.append(_list_item(p, on_play, on_delete, size))

    # Single scroll column so items sit directly under the search bar
    return ft.Column(
        [
            ft.Row([
                ft.Text("已下載", size=18, weight=ft.FontWeight.BOLD, expand=True),
                size_btn,
                layout_btn,
            ]),
            search_field,
            *items,
        ],
        scroll=ft.ScrollMode.AUTO,
        expand=True,
        spacing=6,
    )
