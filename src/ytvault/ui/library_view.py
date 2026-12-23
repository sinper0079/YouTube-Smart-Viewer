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

from ytvault.core.subtitle_select import thumbnail_url_from_filename as _thumbnail_url

# (layout, size) cycles: list-small, list-medium, list-large, grid-small, grid-medium, grid-large
_MODES = [
    ("list", "small"),
    ("list", "medium"),
    ("list", "large"),
    ("grid", "small"),
    ("grid", "medium"),
    ("grid", "large"),
]
_THUMB = {"small": (120, 68), "medium": (200, 112), "large": (320, 180)}
_GRID_RUNS = {"small": 4, "medium": 3, "large": 2}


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
    w, h = _THUMB[size]
    return ft.Container(
        width=w + 16,
        content=ft.Column(
            [
                ft.Stack(
                    [
                        _thumb(p, w, h),
                        ft.Container(
                            content=ft.IconButton(ICONS.PLAY_ARROW, icon_color="white",
                                                   on_click=lambda e, path=p: on_play(path)),
                            alignment=ft.Alignment.CENTER,
                        ),
                    ],
                    width=w,
                    height=h,
                ),
                ft.Text(p.name, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS, size=12),
                ft.Row(
                    [
                        ft.Text(f"{_size_mb(p):.1f} MB", size=11, expand=True),
                        ft.IconButton(ICONS.DELETE, icon_size=16, on_click=lambda e, path=p: on_delete(path)),
                    ],
                    spacing=0,
                ),
            ],
            spacing=4,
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
) -> ft.Column:
    search_field = ft.TextField(
        label="搜尋",
        hint_text="檔案名稱...",
        on_change=lambda e: on_search(e.control.value),
        expand=True,
    )

    def cycle(_e=None):
        if on_mode_change is None:
            return
        try:
            idx = _MODES.index((layout, size))
        except ValueError:
            idx = 0
        nxt = _MODES[(idx + 1) % len(_MODES)]
        on_mode_change(*nxt)

    mode_label = f"{'列表' if layout == 'list' else '格仔'} · {'細' if size == 'small' else '中' if size == 'medium' else '大'}"
    mode_btn = ft.IconButton(
        ICONS.GRID_VIEW if hasattr(ICONS, "GRID_VIEW") and layout == "list" else (ICONS.LIST if hasattr(ICONS, "LIST") else ICONS.MENU),
        tooltip=f"切換排列（而家：{mode_label}）",
        on_click=cycle,
    )

    body_items = []
    shown = files[:40]
    if layout == "grid":
        runs = _GRID_RUNS.get(size, 3)
        row = []
        for p in shown:
            row.append(_grid_item(p, on_play, on_delete, size))
            if len(row) == runs:
                body_items.append(ft.Row(row, spacing=8, wrap=False))
                row = []
        if row:
            body_items.append(ft.Row(row, spacing=8))
        body = ft.ListView(controls=body_items, expand=True, spacing=8)
    else:
        for p in shown:
            body_items.append(_list_item(p, on_play, on_delete, size))
        body = ft.ListView(controls=body_items, expand=True, spacing=4)

    return ft.Column([
        ft.Row([
            ft.Text("已下載", size=18, weight=ft.FontWeight.BOLD, expand=True),
            ft.Text(mode_label, size=12),
            mode_btn,
        ]),
        search_field,
        body,
    ], expand=True)
