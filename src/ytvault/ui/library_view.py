"""
Library view controls.
"""

import re
import flet as ft
from pathlib import Path
from typing import Callable, List

# Works on both Flet 0.x (ft.icons) and Flet 1.x (ft.Icons)
ICONS = ft.Icons if hasattr(ft, "Icons") else ft.icons

# Image fit enum differs across Flet versions
_IMAGE_FIT = getattr(ft, "ImageFit", None) or getattr(ft, "BoxFit", None)
_FIT_COVER = getattr(_IMAGE_FIT, "COVER", None) if _IMAGE_FIT else None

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
    # Keep the row simple so it works on both Flet 0.x and 1.x
    leading = None
    if thumb:
        img_kwargs = {"src": thumb, "width": 120, "height": 68}
        if _FIT_COVER is not None:
            img_kwargs["fit"] = _FIT_COVER
        leading = ft.Image(**img_kwargs)
    else:
        icon_name = ICONS.MOVIE if hasattr(ICONS, "MOVIE") else ICONS.PLAY_ARROW
        leading = ft.Icon(icon_name, size=36)
    return ft.ListTile(
        leading=leading,
        title=ft.Text(p.name, max_lines=2, overflow=ft.TextOverflow.ELLIPSIS),
        subtitle=ft.Text(f"{size_mb:.1f} MB"),
        trailing=ft.Row(
            [
                ft.IconButton(ICONS.PLAY_ARROW, on_click=lambda e, path=p: on_play(path)),
                ft.IconButton(ICONS.DELETE, on_click=lambda e, path=p: on_delete(path)),
            ],
            tight=True,
        ),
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
        try:
            list_view.controls.append(_file_row(p, on_play, on_delete))
        except Exception:
            # Never let a single bad file crash the whole page
            list_view.controls.append(
                ft.ListTile(
                    title=ft.Text(p.name, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS),
                    subtitle=ft.Text("（無法顯示縮圖）"),
                    trailing=ft.IconButton(ICONS.PLAY_ARROW, on_click=lambda e, path=p: on_play(path)),
                )
            )
    return ft.Column([
        ft.Text("已下載", size=18, weight=ft.FontWeight.BOLD),
        search_field,
        list_view,
    ], expand=True)