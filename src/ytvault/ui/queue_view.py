"""
Queue view controls.
"""

import flet as ft

# Works on both Flet 0.x (ft.icons) and Flet 1.x (ft.Icons)
ICONS = ft.Icons if hasattr(ft, "Icons") else ft.icons

# Flet 1.0 removed ft.ElevatedButton; ft.Button is its replacement.
ELEVATED_BUTTON = getattr(ft, "ElevatedButton", None) or ft.Button


def build_queue_controls(queue_list: ft.ListView, on_start, on_stop, on_retry, mobile: bool = False) -> list:
    if mobile:
        queue_list.height = None
        queue_list.expand = True
    return [
        ft.Text("下載佇列", size=18, weight=ft.FontWeight.BOLD),
        queue_list,
        ft.Row([
            ELEVATED_BUTTON("開始", icon=ICONS.PLAY_ARROW, on_click=on_start),
            ELEVATED_BUTTON("停止", icon=ICONS.STOP, on_click=on_stop),
            ELEVATED_BUTTON("重試失敗", icon=ICONS.REPLAY, on_click=on_retry),
        ], wrap=True),
    ]
