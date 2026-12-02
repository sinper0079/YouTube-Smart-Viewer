"""
Queue view controls.
"""

import flet as ft


def build_queue_controls(queue_list: ft.ListView, on_start, on_stop, on_retry) -> list:
    return [
        ft.Text("下載佇列", size=18, weight=ft.FontWeight.BOLD),
        queue_list,
        ft.Row([
            ft.ElevatedButton("開始", icon=ft.icons.PLAY_ARROW, on_click=on_start),
            ft.ElevatedButton("停止", icon=ft.icons.STOP, on_click=on_stop),
            ft.ElevatedButton("重試失敗", icon=ft.icons.REPLAY, on_click=on_retry),
        ]),
    ]
