"""
Home view controls.
"""

import flet as ft
from typing import Callable

# Works on both Flet 0.x (ft.icons) and Flet 1.x (ft.Icons)
ICONS = ft.Icons if hasattr(ft, "Icons") else ft.icons

# Flet 1.0 removed ft.ElevatedButton; ft.Button is its replacement.
ELEVATED_BUTTON = getattr(ft, "ElevatedButton", None) or ft.Button


def build_home_controls(
    on_fetch,
    on_download,
    on_add_queue,
    on_stream,
    url_field=None,
    mobile: bool = False,
) -> list:
    """Build the main home controls."""
    if url_field is None:
        url_field = ft.TextField(
            label="YouTube URL",
            hint_text="貼上連結...",
            expand=True,
            on_submit=on_fetch,
        )
    controls = _ControlList([
        ft.Text("下載", size=20, weight=ft.FontWeight.BOLD),
        ft.Row([url_field, ELEVATED_BUTTON("取得資訊", on_click=on_fetch)], wrap=mobile),
        ft.Row([
            ELEVATED_BUTTON("下載", icon=ICONS.DOWNLOAD, on_click=on_download),
            ELEVATED_BUTTON("加入佇列", icon=ICONS.QUEUE, on_click=on_add_queue),
            ELEVATED_BUTTON("串流", icon=ICONS.PLAY_CIRCLE, on_click=on_stream),
        ], wrap=True),
    ])
    controls.url_field = url_field
    return controls


class _ControlList(list):
    """List of controls that also exposes the URL TextField as .url_field."""
    url_field = None
