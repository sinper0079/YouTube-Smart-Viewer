"""
Home view controls.
"""

import flet as ft
from typing import Callable


def build_home_controls(
    on_fetch,
    on_download,
    on_add_queue,
    on_stream,
) -> list:
    """Build the main home controls."""
    url_field = ft.TextField(
        label="YouTube URL",
        hint_text="貼上連結...",
        expand=True,
        on_submit=on_fetch,
    )
    return [
        ft.Text("下載", size=20, weight=ft.FontWeight.BOLD),
        ft.Row([url_field, ft.ElevatedButton("取得資訊", on_click=on_fetch)]),
        ft.Row([
            ft.ElevatedButton("下載", icon=ft.icons.DOWNLOAD, on_click=on_download),
            ft.ElevatedButton("加入佇列", icon=ft.icons.QUEUE, on_click=on_add_queue),
            ft.ElevatedButton("串流", icon=ft.icons.PLAY_CIRCLE, on_click=on_stream),
        ]),
    ]
