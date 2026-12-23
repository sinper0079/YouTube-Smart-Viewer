"""
Notification helper for desktop and Android.
"""

import flet as ft
import logging
from typing import Optional

logger = logging.getLogger(__name__)


class Notifier:
    """Simple notification wrapper."""

    def __init__(self, page=None):
        self.page = page

    def notify(self, title: str, message: str, on_click=None):
        logger.info(f"NOTIFY: {title} - {message}")
        if self.page:
            try:
                snack = ft.SnackBar(ft.Text(f"{title}: {message}"), open=True, action="OK")
                if hasattr(self.page, "show_dialog"):
                    # Flet 1.x removed page.snack_bar; dialogs are shown via show_dialog
                    self.page.show_dialog(snack)
                else:
                    self.page.snack_bar = snack
                    self.page.update()
            except Exception:
                pass
        try:
            import subprocess
            subprocess.run(["notify-send", title, message], capture_output=True, timeout=2)
        except Exception:
            pass

    def ask_confirm(self, title: str, message: str) -> bool:
        if not self.page:
            return True
        result = {"ok": False}

        def on_yes(e):
            result["ok"] = True
            dlg.open = False
            self.page.update()

        def on_no(e):
            result["ok"] = False
            dlg.open = False
            self.page.update()

        dlg = ft.AlertDialog(
            title=ft.Text(title),
            content=ft.Text(message),
            actions=[
                ft.TextButton("取消", on_click=on_no),
                ft.TextButton("下載", on_click=on_yes),
            ],
        )
        self.page.dialog = dlg
        dlg.open = True
        self.page.update()
        return result.get("ok", True)
