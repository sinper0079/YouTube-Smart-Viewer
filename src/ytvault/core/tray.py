"""
Optional desktop tray icon.

Minimize the window to hide it; the tray brings it back. If pystray
or Pillow is not installed, the app runs normally without a tray.
"""

from __future__ import annotations

import threading
from pathlib import Path


def start_tray(page, icon_path: Path) -> None:
    """Start a tray icon on a background thread. No-op if deps are missing."""
    try:
        import pystray
        from PIL import Image
    except ImportError:
        return

    try:
        image = Image.open(icon_path) if icon_path.exists() else Image.new("RGB", (64, 64), (30, 30, 30))
    except Exception:
        image = Image.new("RGB", (64, 64), (30, 30, 30))

    def show(_icon=None, _item=None):
        try:
            page.window.visible = True
            page.window.minimized = False
            page.window.skip_task_bar = False
            page.update()
        except Exception:
            pass

    def quit_app(_icon=None, _item=None):
        try:
            icon.stop()
        except Exception:
            pass
        try:
            page.window.destroy()
        except Exception:
            pass

    icon = pystray.Icon(
        "YTVault",
        image,
        "YTVault",
        menu=pystray.Menu(
            pystray.MenuItem("開啟", show, default=True),
            pystray.MenuItem("結束", quit_app),
        ),
    )

    def on_event(e):
        data = str(getattr(e, "data", "") or "").lower()
        if data == "minimize":
            try:
                page.window.skip_task_bar = True
                page.window.visible = False
                page.update()
            except Exception:
                pass
        elif data == "close":
            # Close button hides to tray instead of quitting.
            try:
                page.window.skip_task_bar = True
                page.window.visible = False
                page.update()
            except Exception:
                pass

    try:
        page.window.prevent_close = True
        page.window.on_event = on_event
    except Exception:
        return

    threading.Thread(target=icon.run, daemon=True).start()
